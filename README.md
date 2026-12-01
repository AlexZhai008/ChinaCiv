# ChinaCiv 中国文明地图

这是 Andrej Karpathy 的 [USACIV](https://karpathy.ai/usaciv/) 中国数据移植版。保留了原版 Canvas 六边形地图、美术、迷你地图、地图指针和触屏交互、排行榜、城市视图、专题顾问、Explorer 以及 URL 和 PNG 分享。原版代码和许可证保留在本目录。[上游源码](https://karpathy.ai/usaciv/usaciv-source.zip) · [MIT 许可证](LICENSE)

## 运行

在此目录启动静态文件服务，然后打开 [本地网站](http://127.0.0.1:8765/)。生成数据已内置。

网站首次打开为简体中文。使用顶栏的 English 或简体中文按钮切换，浏览器会记住语言偏好。刷新或切换语言后返回全国地图首页。通过分享链接新打开页面时，可查看链接中的地图视角与专题。

```powershell
python -m http.server 8765 --bind 127.0.0.1 --directory web
```

## 中国数据

- 34 个省级单元、370 个地级或同级制图单元。2024 年 GDP 覆盖 354 个单元，常住人口 346 个；2021–2024 年常住人口序列 302 个，2024 年居民人均可支配收入 219 个（全国 41,314 元，国家统计局公报）。港澳台各指标的年份和人口口径按各自来源记录，缺少 2024 同年数据时对应排行留空。全国统计按国家统计局公报口径。
- Food、Production、Gold 分别对应第一产业增加值、第二产业增加值和 GDP。Science 和 Culture 是有定位记录的普通本科高校和世界遗产项目计数。城市产业区对比城市和全国的同年增加值占比。
- 城市七普（2020）年龄构成覆盖 343 个单元、受教育程度覆盖 321 个，来源依次为：普查年鉴；各地七普公报（经红黑统计公报库转载原文）；其余由 Codex 检索各省、市官方公报后，逐项在所引网页或表格图片中核对，未能核对的一律不用。按“每万人”公布的受教育程度已换算为每 10 万人。港澳台的普查年份和口径不同，未纳入。通勤、职业、房价、失业率等美国口径指标没有可比的中国城市数据，界面中隐藏。
- 机场和港口吞吐量来自民航局、交通运输部。高速公路、高铁和普铁干线使用 OpenStreetMap 完整线数据，沿用原版流程，先将线形投影为六边形连线，再按边过滤。主地图使用原版的公路、铁路、港口、机场和奇观样式。普通本科高校纳入统计产出。机场客运量是吞吐量，港口货物使用公吨。仅有所在城市中心估计坐标的港口保留统计记录，地图上不绘制港口标记。[交通和城市位置核对记录](docs/CHINA-GEOGRAPHY.md)
- 地形用 NOAA ETOPO1。平均海拔 2,700 米以上的六边形按起伏分为“高山”（标准差 ≥ 260 米，画雪峰）和“高原”（< 260 米，按实际地表画草地或裸地）。地表分类取自 ESA WorldCover 2021 的 334 张源瓦片，按 0.05° 采样。六边形内的地类比例为近似取样结果。原版的局部区域视图可放大到六边形，地图基础分辨率仍是 25 公里半径。[WorldCover 来源与许可](scripts/inputs/landcover.json)
- 能源与资源、贸易路线、灾害三块按原版 pipeline 结构由 `pipeline_cn/` 生成（每个数据源一个模块，下载记录 URL 与 SHA-256，builder 输出与原版相同的数据契约）：电厂来自 2025 年中国电厂数据集（Figshare，CC BY 4.0），核电、38 座 2,000 MW 以上的沿海煤电厂和 3 座抽水蓄能电站（2025 年数据集缺失）另以 WRI 全球电厂数据库补缺，沿海电厂放在所在陆地六边形中最接近真实位置处，页岩油气区来自 EIA/ARI 2013 评估（WRI/WVU）；省际货物贸易来自 CEADs 2020 多区域投入产出表；灾害为 CUFED 城市内涝事件（2005–2024）与 CFDID 洪涝灾害库（1994–2023）。军事层不制作：公开地图不得表示军事设施。
- 快照中缺少 2024 年数据的地级单元，由 `pipeline_cn` 的 `cn_city_stats_2024` 补齐：河南、云南、贵州、内蒙古、江苏、黑龙江、安徽各省统计年鉴2025 分市表自动解析；宁夏、浙江、辽宁、甘肃、海南的年鉴表格图片/扫描件及西藏、青海、新疆各地统计公报逐项转录在 [scripts/inputs/city_stats_transcribed.json](scripts/inputs/city_stats_transcribed.json)，每项附原文和文件 SHA-256。仍缺：新疆兵团 10 个城市、玉树州，以及新疆、西藏部分地州的常住人口。
- DataV 行政区作为研究用可视化几何，地图需要按有关要求审核和确认来源许可后再公开发布。港澳等小区域显示位置和数据，单元可能没有独占六边形。
- 地形、地表覆盖、城市位置、电厂、公路和铁路已与独立数据源逐项比对，结果和复现方法见 [地图准确性核验](docs/VERIFICATION.zh-CN.md)。

## 清洗与重建

固定从 [iamchina 数据快照](https://github.com/AlexZhai008/iamchina/tree/9cd1ddbab71ac9924edf0d1239fa48b49f64c32f/web/data) 读取中国地理和指标，并沿用其逐条来源、年份和已下载文件校验记录。国家 GDP 和分省三次产业另核对官方最终核实表及分地区年鉴表。补充七普、分省 GDP 和下载清单在 [scripts/inputs](scripts/inputs)。

```powershell
git clone https://github.com/AlexZhai008/iamchina.git ../chinaciv-source-data
git -C ../chinaciv-source-data checkout 9cd1ddbab71ac9924edf0d1239fa48b49f64c32f
python -m pip install numpy pillow "shapely>=2" openpyxl pyogrio pypinyin
python -m scripts.china_world --data ../chinaciv-source-data/web/data --cache data/raw/chinaciv --classified-cover scripts/inputs/landcover.png
python -m pipeline_cn fetch cn_city_stats_2024; python -m pipeline_cn process cn_city_stats_2024   # 地级市 2024 年补缺数据
# 可选：重新抓取各地公报（七普与 2021–2024 统计公报），生成 scripts/inputs/census7_cities.json、city_bulletins.json
# python -m scripts.collect.census7 census7.jsonl 大连市 ...; python -m scripts.collect.bulletins bulletins.jsonl 大连市 ...
# python -m scripts.collect.merge_bulletins census7.jsonl bulletins.jsonl
python -m scripts.china_data --source ../chinaciv-source-data/web/data --world-index data/china_world_index.json
python -m pipeline_cn all          # 能源与资源、贸易、灾害（须在 china_data 之后运行）
python -m scripts.check_china
```

地理脚本将已缓存的地形与地表样本投影到等积六边形，记录输入来源和 SHA-256。统计脚本统一单位，按行政区代码空间关联，按同年指标计算排名，把未知值写为 null，为原版界面生成数据。上游 `pipeline/` 与 `tests/` 保留，用于理解和验证原版接口。中国数据验证入口是 `scripts.check_china`。如需重新下载源瓦片，可安装 rasterio 后执行 `python -m scripts.fetch_worldcover`。

## 当前覆盖

- [x] 全国地图、城市搜索、公路、铁路、机场、港口及世界遗产地标。
- [x] 城市经济、同类城市、年龄与教育样本、城市专题、地图联动表格和散点图。
- [x] 原版信息面板、分享、响应式交互。
- [ ] 全国逐县统计与更多城市可比较的职业、通勤和房价口径。
- [x] 能源与资源（电厂、页岩油气区）、省际货物贸易路线、洪涝灾害。
- [ ] 有开放许可、带坐标的煤矿和金属矿数据；地级市之间的货物流量。

[USACIV 原版说明](README.usaciv.md)
