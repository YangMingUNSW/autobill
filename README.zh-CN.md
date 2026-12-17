<!-- 图片来自 scripts/readme_art.py（横幅、流程图）和 scripts/demo_screenshots.py（动画、截图），
     数据全部是编的。见 docs/development.md。 -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.zh.svg">
  <img src="docs/images/banner-light.zh.svg" width="100%" alt="AutoBill：把信用卡账单汇总成一封好看的邮件">
</picture>

<p align="center">
  <a href="https://github.com/YangMingUNSW/autobill/actions/workflows/ci.yml"><img src="https://github.com/YangMingUNSW/autobill/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/YangMingUNSW/autobill/releases"><img src="https://img.shields.io/github/v/release/YangMingUNSW/autobill" alt="最新版本"></a>
  <img src="https://img.shields.io/badge/python-3.12%2B-blue" alt="Python 3.12+">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT"></a>
</p>

<p align="center"><a href="README.md">English</a> · <b>简体中文</b></p>

**AutoBill 把农行、建行、中行和工行的信用卡电子账单汇成一封月报。** 自部署服务从专用邮箱收信，按银行格式解析，核对金额，每年一月生成年度回顾。邮件适配 iPhone 自带的邮件 App。

[用样本预览月报](#开始使用) · [配置邮箱](docs/setup.md) · [部署服务](docs/deploy.md) · [了解数据去向](#隐私)

> **版本说明**　最新发行版为 [v0.3.0](https://github.com/YangMingUNSW/autobill/releases/tag/v0.3.0)。本页介绍 `main`。主分支会标出实收账单份数和待核对项目，并固定报表汇率。月报默认不再附完整数据库，升级前请查看[备份、恢复与可选监测](docs/operations.md)及[变更记录](CHANGELOG.md)。

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/demo-month-dark.webp">
        <img src="docs/images/demo-month-light.webp" width="320" alt="月度邮件：往下滑到本期消费，轻点餐饮，这一类的每一笔依次展开">
      </picture>
      <br><sub><b>月报</b> · 轻点分类，看这一类的每一笔</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/demo-year-dark.webp">
        <img src="docs/images/demo-year-light.webp" width="320" alt="年度回顾：轻点餐饮，12 个月的柱子跟着变成这一类的高度；再点 9 月，单独看这个月">
      </picture>
      <br><sub><b>年度回顾</b> · 先选分类，再选月份</sub>
    </td>
  </tr>
</table>

<p align="center"><sub>动画和截图使用编造的演示数据，不是任何人的真实账单。</sub></p>

> [!NOTE]
[项目路线图](docs/project.md)

## 功能
- **确定性解析**：固定规则，不经过 AI，每份账单都和银行印的汇总数逐项核对。
- **一个账单月一封邮件**：收齐或等待期结束后发，标明实收数量和需核对状态，不会每来一张卡发一封。
- **轻点看明细**：分类、商户和全部流水都能在邮件里展开；全用 CSS，不从网上加载任何东西。
- **多币种**：保留原币种，按账单邮件当天的汇率（[Frankfurter](https://frankfurter.dev)）折算人民币。
- **分类**：先按关键词规则分，规则分不出来的商户可以交给你自己配置的 AI 接口。
- **邮箱只读**：不删信、不移动、不标已读。
- **提醒**：不认识的邮件、解析失败、新卡号、连续两轮收信失败时发一封，同一个问题只发一次。
- **备份**默认只保存在本地。异地备份请先配置[加密导出和还原](docs/operations.md)。
- **年度回顾**：每年 1 月一封，每月一根柱子，还有分类、商户、货币和各张卡。

## 邮件里有什么
<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/images/email-spending.png" alt="本期消费：分类圆环图，明显偏离平时的分类下面写着比平时多多少">
      <p><b>本期消费</b>：分类圆环图和比上期。明显偏离平时（前 3 期的中位数）的分类会标出"比平时多/少 ¥X"，只展示、不评判。轻点一个分类（或下面花得最多的商户），就能看到它背后的每一笔。</p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/images/email-transactions.png" alt="展开后的全部流水：按日期分组，每笔写明哪张卡、什么分类">
      <p><b>全部流水</b>：所有卡的流水合在一张表里，按日期分组，默认折叠、轻点展开；外币消费以当地币种为主，附折合人民币。</p>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img src="docs/images/email-trend.png" width="480" alt="近 6 期：每期一根柱子，写着金额，本期高亮">
      <p><b>近 6 期</b>：每期账单一根柱子，上面写着金额，本期高亮，附平均值。</p>
    </td>
  </tr>
</table>

邮件一开头是本期应还和这一期消费的日期，以及每张卡的出账日、还款日和应还金额（外币卡同时给出原币种），最后是花得最多的商户。只展示还款日，不做还款提醒。

<details>
<summary><b>更多截图</b>：首屏的浅色和深色、年度回顾、标准账单</summary>
<br>
<p align="center">
  <img src="docs/images/email-light.png" width="260" alt="月度邮件首屏（浅色）：本期应还、各张卡的出账日和还款日、本期消费">
  &nbsp;
  <img src="docs/images/email-dark.png" width="260" alt="同一封邮件的深色模式">
  &nbsp;
  <img src="docs/images/year-review.png" width="260" alt="年度回顾的第一屏：全年消费和每月一根柱子">
</p>
<p align="center"><img src="docs/images/statement.png" width="260" alt="标准账单：付款信息和账户摘要"></p>
<p align="center"><sub>可选命令 <code>autobill statement</code> 把每份账单生成统一格式的 HTML 和 PDF。</sub></p>
</details>

## 工作原理
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/pipeline-dark.zh.svg">
  <img src="docs/images/pipeline-light.zh.svg" width="100%" alt="AutoBill 的工作流程：银行的电子账单进到你的邮箱，只读取、不改动；用固定规则解析并对账，存进你服务器上的 SQLite，折成人民币、按分类汇总，发到苹果邮件。">
</picture>

AutoBill 每 30 分钟读一次邮箱文件夹里的新账单，解析、对账后存进 SQLite。一个月该出账的卡都出账了（或者最慢那张卡的账单日过了一周），就发这个月的邮件；之后才到的账单再补发一封（没有消费、也不用还钱的不补发），和同月的邮件折叠在同一个对话里。

## 隐私
- **邮箱只读**：用 `EXAMINE` 打开文件夹、用 `BODY.PEEK[]` 取信，不删、不移动、不标已读。
- **本地存储**。升级后默认不再发送数据库。只有启用备份并显式设置 `backup.attach_database: true` 才会随月报发送完整、未加密的 SQLite 副本。
- 可选的[外部监测](docs/operations.md)仅在配置后发送空的 HTTPS 成功信号。
- **其他对外连接**：你自己的 IMAP 和 SMTP 服务器；[Frankfurter](https://frankfurter.dev)，只收到币种和日期；以及你配置了才会用的 AI 接口，只收到商户名、地点和币种，不含金额、日期和卡号。
- **邮件不加载任何东西**：没有外部图片、没有追踪像素、没有脚本。

完整的安全说明见 [SECURITY.md](SECURITY.md)。

## 支持的银行
| 银行 | 账单格式 | 状态 |
|---|---|---|
| 中国农业银行 | HTML 邮件 | ✅ 已支持 |
| 中国建设银行 | HTML 邮件 | ✅ 已支持 |
| 中国银行 | PDF 附件 | ✅ 已支持（含多卡合并账单） |
| 中国工商银行 | HTML 邮件 | ✅ 已支持（含一个账户多个币种） |

## 开始使用
### Docker
服务器上只需要 Docker：

```bash
mkdir -p autobill/data && cd autobill
curl -fsSLO https://raw.githubusercontent.com/YangMingUNSW/autobill/main/compose.yaml
curl -fsSL https://raw.githubusercontent.com/YangMingUNSW/autobill/main/config.example.yaml -o data/config.yaml
curl -fsSL https://raw.githubusercontent.com/YangMingUNSW/autobill/main/autobill.env.example -o autobill.env
chmod 600 autobill.env                  # 这个文件要放邮箱密码，只让自己能读
printf "AUTOBILL_UID=%s\nAUTOBILL_GID=%s\n" "$(id -u)" "$(id -g)" > .env   # 容器以你的身份运行
# 填好 data/config.yaml 和 autobill.env（邮箱密码），然后：
docker compose run --rm autobill check-mailbox   # 检查能不能登录邮箱
docker compose up -d                             # 启动：每 30 分钟运行一次
```

镜像发布在 `ghcr.io/yangmingunsw/autobill`，支持 `linux/amd64` 和 `linux/arm64`，云服务器、NAS、苹果芯片的 Mac 都能跑。完整步骤、邮箱设置和日常命令见 [docs/deploy.md](docs/deploy.md) 和 [docs/setup.md](docs/setup.md)。

### 本地试用（不需要邮箱）
需要 [uv](https://docs.astral.sh/uv/) 和 Git，使用仓库自带的脱敏样本：

```bash
git clone https://github.com/YangMingUNSW/autobill.git
cd autobill
export AUTOBILL_DATA_DIR=/tmp/autobill-dev             # 临时的数据目录
uv run autobill import-dir tests/fixtures --no-send    # 导入样本
uv run autobill preview-email --cycle 2026-09          # 把 9 月的邮件生成 HTML 文件
uv run autobill report --month 2026-08                 # 8 月的汇总
uv run autobill year-review --year 2026                # 今年到目前为止，文字版
```

Windows 的 PowerShell 里，把第三行换成 `$env:AUTOBILL_DATA_DIR = "$env:TEMP\autobill-dev"`。

## 文档
| 路径 | 内容 |
|---|---|
| [docs/project.md](docs/project.md) | 总览、第一版范围、已定决策、架构、风险 |
| [docs/architecture.md](docs/architecture.md) | 代码结构：每一步在哪个文件，想改什么去哪里 |
| [docs/](docs/README.md) | 各模块设计、各家银行的账单格式规格、开发流程、操作手册 |
| [tests/fixtures/](tests/fixtures/README.md) | 作者本人的真实账单，已脱敏（只去掉了身份信息） |
| [CHANGELOG.md](CHANGELOG.md) | 版本变更记录 |
| [CLAUDE.md](CLAUDE.md) | 给 AI 编程助手看的项目规则 |

设计文档用简体中文；代码、注释和 commit message 用英文。

## 常见问题
<details>
<summary><b>为什么用邮件，不做 App？</b></summary>

邮件会自己送到，永久存在邮箱里，什么都不用装，下载过没网也能看。苹果邮件和 Safari 用的是同一个内核，所以能做出 iOS App 的样子和手感。在中国大陆也照样能用：收信、发信都是服务器做的，手机只要能收邮件就行（iCloud 邮件在大陆可以正常收发）。
</details>

<details>
<summary><b>Gmail、Outlook 里能看吗？</b></summary>

邮件只为 iPhone 上的苹果邮件设计，也只在那里测试过。别的邮件客户端可能会丢掉样式，或者点不开折叠的部分。
</details>

<details>
<summary><b>支持我的银行吗？</b></summary>

目前支持农业银行、建设银行、中国银行和工商银行。每家银行的账单格式写在 [docs/banks/](docs/banks/README.md)，加一家新银行需要几份脱敏后的样本账单。请先开一个 issue，千万不要附上真实账单。
</details>

<details>
<summary><b>AI 能看到什么？</b></summary>

默认什么都看不到，你配置了接口才会用。用的时候，它只收到关键词规则分不出来的那些商户的名字、地点和币种；看不到金额、日期和卡号，也从来不用来解析账单或计算金额。
</details>

<details>
<summary><b>服务器没了怎么办？</b></summary>

请事先把加密副本和独立的密钥分别保存在服务器外，见[恢复演练](docs/operations.md)。
</details>

## 致谢
- [Frankfurter](https://frankfurter.dev)：免费的汇率接口，数据来自欧洲央行的参考汇率。
- [pdfplumber](https://github.com/jsvine/pdfplumber)、[Beautiful Soup](https://www.crummy.com/software/BeautifulSoup/)、[lxml](https://lxml.de)：用来读账单。
- [Jinja](https://jinja.palletsprojects.com)、[Typer](https://typer.tiangolo.com)、[Pydantic](https://docs.pydantic.dev)、[uv](https://docs.astral.sh/uv/)。
- 苹果的[人机界面指南](https://developer.apple.com/design/human-interface-guidelines/)：邮件的样子和手感以它为目标。

## License
[MIT](LICENSE) © Larry Row
