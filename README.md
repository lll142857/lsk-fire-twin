# LSK Fire Twin

**[Launch the English demo](https://lll142857.github.io/lsk-fire-twin/)** · [中文在线演示](https://lll142857.github.io/lsk-fire-twin/zh.html)

The simulation opens at 59.5 seconds. Select **067 reroute** to watch a simulated LED change direction. The demo uses archived data and has no connection to real fire safety equipment.

一层火灾疏散数字孪生研究原型，提供中文和英文界面。用 LSK 的 IFC 几何、FDS 火场、人员轨迹和虚拟测点，比较原联算结果与浏览器里的灯控建议。整楼用于定位，联算只覆盖 1F。**仅用于仿真研究和课堂演示，不能用于现场疏散、消防控制或验收。**

![F01 联动控制台](docs/console.png)

## 快速启动

克隆后在仓库根目录运行下列命令。构建只需 Python 3.10 或以上版本的标准库。

```sh
python scripts/build.py
```

打开 `dist/index.html`，英文版为 `dist/en.html`。两个页面共用数据文件，离线分发时请复制整个 `dist` 文件夹。推荐桌面 Chrome 或 Edge。也可以在本机运行 `python -m http.server 8000 --bind 127.0.0.1 --directory dist`。

## 三分钟演示

1. 启动时暂停在 59.5 s，选中 067 号灯段。原 D4 指向 E2，控制台建议指向 E1。点击「067 改向示例」，从 49.5 s 观察建议撤绿再恢复。黄色虚线表示选中段的计算路径。
2. 封锁 E1，查看路径和方向变化。尝试断开关联空气测点、模拟丢包或误报中止。点击「恢复默认」清除干预。控制台重播会从零开始并清除干预。
3. 打开「系统架构」查看五层状态。「火场知识库」可以切换 A、D3、D4 并拖动时间查看热释放速率。「事件与导出」提供当前模拟消息和 JSON 快照。
4. 「整楼监测」中点击重播，观看从整楼到一层的自动联动。「传感网络」支持查点和导出 CSV。「灯控推演」独立展示预测和路径成本。「双组复盘」可追踪人员、比较指标。

## 数据边界

三次运行使用 F01 同一火源。每组 1,000 人，到达本层楼梯入口计为完成。时间单位为秒。

| 运行 | 50% 到达 | 95% 到达 | 全部到达 | 用途 |
| --- | ---: | ---: | ---: | --- |
| A | 160.90 | 334.08 | 444.08 | 无灯对照，双组回放 |
| D3 | 130.40 | 257.60 | 283.40 | 参考场，知识库曲线 |
| D4 | 132.00 | 256.20 | 283.70 | 有灯联算，联动主视图 |

D4 原策略使用 D3 预测参考，末段由 A 补齐。控制台使用截至当前时刻的 D4 虚拟读数、趋势外推和 Dijkstra。覆盖操作只改变实验输出，原始轨迹、门扇、烟气和统计结果保持不变。仅凭这些记录无法评价新策略对疏散时间的影响。

组员的独立标定实验有 45 个火源场景、85 个探测器。本仓库没有该数据集、适用的 CNN 权重、云端训练服务或实体设备连接。[架构与数据契约](docs/architecture.md) 说明替代方法和后续接入位置。

## 修改和验证

| 路径 | 作用 |
| --- | --- |
| `src/console.js`、`src/console.css` | 双语控制台、架构视图、知识库、导出 |
| `src/gateway.js` | 传感汇总、模拟状态机、回执及干预 |
| `src/viewer/` | 原始回放、渲染、传感、策略与翻译词表 |
| `data/` | 浏览器运行所需的归档数据与提取结果 |
| `scripts/` | 构建、翻译及可选的原始数据导入 |
| `tests/browser.cjs` | 中英文断网浏览器回归测试 |

修改源码后重新构建。原回放界面的中文改动需同步更新 `src/viewer/en_lexicon.json` 或 `overlay_lang.json`。测试额外需要 Node.js 和 Playwright。

```sh
python scripts/build.py
npm install
npx playwright install chromium
npm test
```

已有 Chrome 时可用环境变量 `CHROME_PATH` 指定浏览器可执行文件，跳过浏览器安装。导入原始交付包为可选步骤，执行 `python scripts/import_archive.py <LSK_F01_Twin_Full目录>` 会覆盖 `data/` 中的派生文件。本仓库不含 FDS 求解器、原始 IFC、求解重启文件和组员 PPT。

## GitHub Pages

推送到 `main` 后，GitHub Actions 会重新构建并发布 `pages/`。网站首页默认英文，`zh.html` 为中文版。在线版按需加载烟雾数据，离线版仍可双击打开。要在本机预览在线版，先完成上面的构建，再运行以下命令。

```sh
python scripts/build_pages.py
python -m http.server 8000 --bind 127.0.0.1 --directory pages
```

本仓库和演示站点均为公开访问。新增楼层几何、设备点位或模拟数据前请核对分享范围。
