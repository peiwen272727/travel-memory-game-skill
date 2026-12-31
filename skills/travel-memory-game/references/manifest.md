# 旅程清单与步行路线

一份 UTF-8 JSON 清单对应一段旅程。按游览顺序排列 `stops`，同一站的照片放进同一个 `photos` 数组。没有坐标也能构建。

## 从照片到游戏

以下命令从技能目录运行，假设照片副本在 `trip/photos/`。需要 Python 3.10+ 和 Pillow。

```sh
python -m pip install Pillow
python scripts/build_game.py scan trip/photos --out trip/draft.json
```

扫描会递归读取 JPEG、PNG 和 WebP，一张照片生成一站。按可读的 EXIF 拍摄时间排序，缺时间的排在最后，同一时间按文件名和路径排序。检查跳过的文件，把草稿另存为同目录的 `trip.json`，再改站名、日期和顺序。再次到访同一地点可以另建一站。

```sh
python scripts/build_game.py build trip/trip.json --out trip/walk.html
```

打开 `walk.html` 即可离线试玩。扫描和构建默认拒绝覆盖。仅对同一命令生成且未经编辑的输出使用 `--force`。

## 字段

| 层级 | 字段 | 填写方式 |
| --- | --- | --- |
| 旅程 | `title`、`stops` | 必填。非空标题和站点数组，空数组也有效 |
| 旅程 | `id`、`subtitle` | 可选。非空标识和副标题。缺少标识时自动生成 |
| 站点 | `name`、`photos` | 必填。非空站名和照片数组，暂无照片可填 `[]` |
| 站点 | `id`、`day`、`note` | 可选。标识须非空且全程唯一，默认按顺序生成 `stop-1` 等。日期与笔记均为文本 |
| 站点 | `lat`、`lon` | 可选，成对填写十进制度数。纬度 −90 至 90，经度 −180 至 180 |
| 站点 | `confidence` | `confirmed` 已核实，`approximate` 待确认，`unknown` 未知。前两种需要坐标 |
| 站点 | `approach` | 可选。从上一站到本站的有序 `[纬度, 经度]` 数组，手工路线至少两个点。首站省略 |
| 站点 | `dialogue` | 可选。每条对话含非空文本 `name` 和 `text` |
| 照片 | `src` | 必填。相对清单所在目录的图片路径 |
| 照片 | `kind`、`caption` | 可选。`memory` 回忆照为默认值，`street` 外景，`inside` 室内。`caption` 为图注文本 |

例如 `trip/trip.json` 引用 `trip/photos/day1/pier.jpg`，写作 `photos/day1/pier.jpg`。使用正斜杠，避免绝对路径、网址、`./`、`../`、符号链接和目录联接。扫描目录须位于草稿目录内或与其相同。构建只嵌入已支持的字段。

以下地名与坐标均为虚构，使用时替换图片路径和内容。

```json
{
  "title": "风铃港的午后",
  "stops": [
    {
      "name": "旧码头",
      "lat": 0.001, "lon": 0.002, "confidence": "confirmed",
      "photos": [{"src": "photos/day1/pier.jpg", "kind": "street"}]
    },
    {
      "name": "蓝窗小店",
      "confidence": "unknown",
      "photos": [{"src": "photos/shop.jpg", "kind": "inside", "caption": "窗边的风铃"}],
      "dialogue": [{"name": "虚构向导", "text": "你看见几串风铃？"}]
    }
  ]
}
```

## 可选的离线路网

有坐标时默认视作 `approximate`，包括扫描得到的 GPS。无坐标时默认为 `unknown`。核对拍摄位置、入口和道路一侧后，再把相邻两站标为 `confirmed`。默认只为这样的站点对寻路。

已有 OpenStreetMap 路网可直接使用。需要联网取数时，在 [Overpass Turbo](https://overpass-turbo.eu/) 缩放到覆盖行程及绕行空间的小片公开街区，运行以下[查询](https://wiki.openstreetmap.org/wiki/Overpass_API/Overpass_QL)。只提交街区范围，避免上传照片或逐站轨迹。

```overpass
[out:json][timeout:25];
way["highway"]({{bbox}})->.roads;
(.roads; node(w.roads););
out body geom;
```

把原始 Overpass JSON 保存为 `trip/streets.json`，保留 `elements`、道路的 `nodes`、`geometry` 和标签。GeoJSON 缺少脚本需要的结构。后续计算均在本地进行。

```sh
python scripts/route.py trip/trip.json trip/streets.json --out trip/routed.json
python scripts/build_game.py build trip/routed.json --out trip/walk-routed.html
```

- `route.py` 只写入清单同目录的新文件。用 `--max-snap 30` 把站点到道路的最大距离从默认 60 米改为 30 米。加 `--include-approximate` 可纳入待确认坐标，未知站始终跳过。
- 脚本按通行标签筛选道路，通过共享节点计算最短步行路径。端点落在路网上，不延伸到照片定位点。超出范围、断路或端点重合时保留示意虚线。路线仅供回忆展示，不代表实际行走记录或现场通行情况。
- 手工修正时把路线写在抵达站，例如 `"approach": [[0.001, 0.002], [0.001, 0.003]]`。已有路线会保留。改动站序或坐标后，删除受影响站点和下一站的旧 `approach`，再重新寻路。

## 署名与隐私

公开使用 OSM 路线时，在游戏内显眼处标注 [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)，保留许可链接。另行分发路网数据时查阅 [OSM 署名与 ODbL 说明](https://osmfoundation.org/wiki/Licence/Attribution_Guidelines)。外部照片应有使用授权，按许可保留作者、来源及改动说明。

构建会将照片重新编码为最长边不超过 2048 像素的 JPEG，去掉原图元数据。HTML 仍含可提取的图片和清单中的日期、坐标、路线、文字。仅改为 `unknown` 不会删除已有坐标。分享前逐项检查，移除敏感内容并重新构建。未经同意不要公开私人旅程。
