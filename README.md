# 航标巡检调度中心

接收巡检任务请求，分配可过期的航道巡检租约并核对完成回执与设备状态上报。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/HandoverView.vue       交接接班工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py   通用查询/导出/登记/动作接口
│   ├── app/routers/handover.py   交接接班固定路由（先于动态模块路由注册）
│   ├── app/routers/filters.py    列表与下载共用的筛选条件核定
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/handover.py 交接接班领域服务（独立台账）
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 航标登记 | `beacon` | 航标 | 航标编号、航标类型、安装位置 |
| 航段划分 | `waterway` | 航段 | 航段名称、起点坐标、终点坐标 |
| 巡检路线 | `route` | 巡检路线 | 路线名称、包含航段、巡检周期 |
| 巡检排期 | `schedule` | 巡检排期 | 计划日期、巡检路线、船员班组 |
| 船员档案 | `crew` | 船员 | 船员姓名、技术等级、证书编号 |
| 巡检报告 | `inspection` | 巡检报告 | 报告日期、巡检路线、巡检结果 |
| 维修记录 | `maintenance` | 维修记录 | 维修日期、维修内容、更换部件 |
| 故障上报 | `fault` | 故障上报 | 故障时间、故障现象、影响范围 |
| 备件管理 | `sparepart` | 备件 | 备件名称、规格型号、现有数量 |
| 气象记录 | `weather` | 气象记录 | 记录日期、风速风向、浪高等级 |
| 船舶轨迹 | `vessel` | 船舶轨迹 | 船舶名称、轨迹时间、途经航段 |
| 航行通告 | `notice` | 航行通告 | 通告编号、发布单位、发布时间 |
| 灯光检测 | `light` | 灯光检测 | 检测日期、光强读数、闪烁频率 |
| 电源状态 | `power` | 电源状态 | 航标编号、电池电压、太阳能板功率 |
| 信号测试 | `signal` | 信号测试 | 测试时间、信号频率、信号强度 |
| 浮标定位 | `position` | 浮标定位 | 浮标编号、当前经度、当前纬度 |
| 塔台巡检 | `tower` | 塔台巡检 | 塔台编号、结构评估、防腐状态 |
| 电池日志 | `battery` | 电池日志 | 电池编号、安装日期、预期寿命 |
| 太阳能板 | `panel` | 太阳能板 | 板体编号、额定功率、清洁日期 |
| 通信检查 | `commcheck` | 通信检查 | 检查时间、通信设备、信号质量 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 交接接班

船舶轨迹与巡检路线的列表和清单下载共用记录查询，两个入口的筛选条件统一由
`app/routers/filters.py` 的 `accepted_filters` 核定：只接受各模块自己的 `LIST_FIELDS`，
出现其他模块字段或未知字段直接 400；普通查询不会吃到别的模块筛选字段。导出与重发旧清单
共用 `app/services/csv_export.py`，列名、行顺序和 `= + - @` 开头值的单引号转义保持不变。

交接领域数据存放在独立台账（`ledgers` 表），与各业务模块记录分开：

| 接口 | 说明 |
| --- | --- |
| `GET /api/route-coverage` | 核对航次实际经过各路线的哪些航段，筛选只认船舶轨迹字段 |
| `POST /api/handovers` | 签认交接，留存当时航次/路线快照，返回交接编号 |
| `GET /api/handovers`、`GET /api/handovers/{编号}` | 查询交接及快照是否过期 |
| `POST /api/records/correct` | 更正船舶轨迹通行航段或路线航段，受影响路线挂“待重新核对”，旧交接快照标记过期 |
| `GET /api/route-status`、`GET /api/routes/pending-review` | 每条路线现在能否接班、是否待重新核对、有效办理人 |
| `POST /api/route-takeover` | 值班员按路线提交接班；无覆盖航段不可领，同一路线不能被两人领取 |
| `POST /api/field-receipts` | 码头现场接班台独立留档，签收即视为值守开始 |
| `GET /api/field-receipts/{编号}` | 另一窗口按签收编号查现场签收 |
| `POST /api/field-receipts/backfill` | 路线工作台补登，只认现场签收人和签收当时覆盖，重复补登仍只有一笔 |
| `POST /api/checklist/hold`、`/release`、`GET /holds` | 暂扣/放行按旧范围返回的清单，暂扣期间列表与下载返回 423 |
| `GET /api/checklist/reissue?module=&handover_no=` | 按交接编号重发旧清单，只引用签认当时快照，不把新航次套回昨天 |

规则要点：

- 没人可以用过期清单接走没有覆盖的区段：接班时按当前覆盖重新判定，无命中航次或航段未全覆盖即拒绝。
- 现场签收独立留档，不依赖路线工作台入账；补登认现场签收的人和当时覆盖，不按更正后的航次补写旧依据。
- 重发旧清单与实时导出共用同一份 CSV 渲染（旧列名、行顺序、等号值转义一致），但数据取自交接快照。
