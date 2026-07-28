# Chrome Extensions Sync

通过 GitHub Actions 每天自动从 Chrome Web Store 下载扩展，检查版本更新，有更新则替换提交到仓库。适用于保存扩展离线包、固定版本、或自建扩展分发源。

## 添加扩展（只需编辑一个文件）

打开 `extensions.json`，在 `extensions` 数组里加一行即可。支持以下任意格式，**混合使用都可以**：

### 方式一：直接粘贴商店页面链接（最推荐）

打开 Chrome Web Store 扩展页面，复制地址栏链接粘贴进去：

```json
{
  "extensions": [
    "https://chromewebstore.google.com/detail/ab-download-manager-browse/bbobopahenonfdgjgaleledndnnfhooj"
  ]
}
```

新格式 `chromewebstore.google.com` 和旧格式 `chrome.google.com/webstore` 都支持，带不带扩展名段都行。

### 方式二：粘贴 CRX 下载链接

```json
{
  "extensions": [
    "https://clients2.google.com/service/update2/crx?response=redirect&prodversion=120.0&acceptformat=crx2,crx3&x=id%3Dbbobopahenonfdgjgaleledndnnfhooj%26uc"
  ]
}
```

### 方式三：只写扩展 ID

```json
{
  "extensions": [
    "bbobopahenonfdgjgaleledndnnfhooj"
  ]
}
```

### 方式四：对象格式，附带自定义名称

如果不想用扩展的官方名称，可以用对象形式自定义：

```json
{
  "extensions": [
    {
      "url": "https://chromewebstore.google.com/detail/nngceckbapebfimnlniiiahkandclblb",
      "name": "我的扩展"
    }
  ]
}
```

也支持直接写 ID：

```json
{
  "extensions": [
    {
      "id": "nngceckbapebfimnlniiiahkandclblb",
      "name": "我的扩展"
    }
  ]
}
```

## 完整示例

```json
{
  "chrome_version": "120.0",
  "extensions": [
    "https://chromewebstore.google.com/detail/ab-download-manager-browse/bbobopahenonfdgjgaleledndnnfhooj",
    "https://chromewebstore.google.com/detail/nngceckbapebfimnlniiiahkandclblb",
    "cjpalhdlnbpafiadejdccjcbihfdefho",
    {
      "url": "https://chromewebstore.google.com/detail/扩展名/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "name": "自定义名称"
    }
  ]
}
```

## 工作流程

```mermaid
flowchart TD
    A[读取 extensions.json] --> B[遍历每个扩展]
    B --> C[从链接/ID 提取扩展 ID]
    C --> D[构建 CRX 下载 URL]
    D --> E[下载 .crx]
    E --> F[解析 CRX3 头部<br/>跳过 header 找到 ZIP]
    F --> G[从 ZIP 读 manifest.json<br/>提取 version 和 name]
    G --> H{版本与 versions.json<br/>记录相同?}
    H -->|是| I[删除临时文件]
    H -->|否| J[替换正式 .crx<br/>更新 versions.json]
    I --> K{还有下一个?}
    J --> K
    K -->|是| B
    K -->|否| L{有更新?}
    L -->|是| M[git commit + push]
    L -->|否| N[跳过]
```

## 更新频率

每天北京时间 12:00 自动运行，也可在 Actions 页面手动触发。

## 仓库结构

```
chrome-extensions-sync/
├── .github/workflows/sync-extensions.yml   # GitHub Actions 工作流
├── scripts/update_extensions.py            # 核心脚本
├── extensions.json                         # 扩展配置（你只需编辑这个）
├── versions.json                           # 版本记录（自动生成）
├── extensions/                             # CRX 文件（自动生成）
│   ├── bbobopahenonfdgjgaleledndnnfhooj.crx
│   └── nngceckbapebfimnlniiiahkandclblb.crx
└── .gitignore
```

## 使用步骤

1. 新建一个**公开仓库**（私有仓库的 raw 链接需要 token）
2. 把本目录所有文件推上去，保持目录结构
3. 开启写入权限：Settings → Actions → General → Workflow permissions → 选 **"Read and write permissions"** → Save
4. 手动触发一次测试：Actions → "Sync Chrome Extensions" → Run workflow

## 下载地址

```
https://raw.githubusercontent.com/<你的用户名>/<仓库名>/main/extensions/<扩展ID>.crx
```

## 技术细节

- **CRX 解析**：纯 Python 标准库实现，兼容 CRX2 和 CRX3 格式，不依赖第三方库
- **版本比对**：通过 `versions.json` 记录上次版本，只有版本号变化才替换文件并提交
- **无变化不提交**：避免仓库产生无意义提交历史
- **文件编码**：UTF-8 无 BOM，LF 换行
