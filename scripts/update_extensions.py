#!/usr/bin/env python3
"""
从 Chrome Web Store 下载扩展，检查版本更新，有更新则替换。

配置文件 extensions.json 支持三种添加方式（混合使用均可）：
  1. 直接粘贴 Chrome Web Store 页面链接
     "https://chromewebstore.google.com/detail/扩展名/bbobopahenonfdgjgaleledndnnfhooj"
  2. 直接粘贴 CRX 下载链接
     "https://clients2.google.com/service/update2/crx?...&x=id%3Dbbobopahenonfdgjgaleledndnnfhooj%26uc"
  3. 只写扩展 ID（32 位小写字母数字）
     "bbobopahenonfdgjgaleledndnnfhooj"

也可以用对象形式附带自定义名称：
  {"url": "https://chromewebstore.google.com/detail/.../bbobopahenonfdgjgaleledndnnfhooj", "name": "我的扩展"}

输出 versions.json 版本记录，通过 GITHUB_ENV 传递结果给后续 workflow 步骤。
"""
import json
import os
import re
import struct
import zipfile
import io
import urllib.request
import urllib.error
from urllib.parse import urlparse, parse_qs, unquote
from datetime import datetime, timezone, timedelta

REPO_ROOT = os.environ.get('GITHUB_WORKSPACE') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTENSIONS_FILE = os.path.join(REPO_ROOT, 'extensions.json')
VERSIONS_FILE = os.path.join(REPO_ROOT, 'versions.json')
EXTENSIONS_DIR = os.path.join(REPO_ROOT, 'extensions')

# 扩展 ID 格式：32 位小写字母 a-z 或数字 0-9
EXT_ID_RE = re.compile(r'[a-z]{32}')


def extract_id(item):
    """从配置项提取扩展 ID。

    支持三种输入：
      - 纯 ID（32 位小写）
      - Chrome Web Store 页面链接（旧/新格式，ID 在路径末段）
      - CRX 下载链接（ID 在 x 参数里，URL 编码）
    """
    if isinstance(item, dict):
        # 对象形式：优先取 id 字段，否则从 url 字段提取
        if item.get('id'):
            return item['id'].strip().lower()
        if item.get('url'):
            return extract_id(item['url'])
        return None

    s = item.strip()

    # 1. 纯 ID
    if re.fullmatch(r'[a-z]{32}', s):
        return s

    # 2. URL
    parsed = urlparse(s)
    if parsed.scheme in ('http', 'https'):
        # CRX 下载 URL：参数 x=id%3DID%26uc
        if 'clients2.google.com' in parsed.netloc:
            qs = parse_qs(parsed.query)
            x_val = qs.get('x', [''])[0]
            m = EXT_ID_RE.search(x_val)
            if m:
                return m.group(0)

        # Chrome Web Store URL：路径最后一段是 ID
        # 新格式 https://chromewebstore.google.com/detail/扩展名/ID
        # 旧格式 https://chrome.google.com/webstore/detail/扩展名/ID
        path = parsed.path.rstrip('/')
        segments = path.split('/')
        for seg in reversed(segments):
            seg = unquote(seg)
            if re.fullmatch(r'[a-z]{32}', seg):
                return seg

        # 兜底：在整个 URL 里搜索 32 位 ID
        m = EXT_ID_RE.search(s)
        if m:
            return m.group(0)

    return None


def build_url(ext_id, chrome_version):
    """构建 Chrome Web Store 的 CRX 下载 URL"""
    return (
        f"https://clients2.google.com/service/update2/crx"
        f"?response=redirect&prodversion={chrome_version}"
        f"&acceptformat=crx2,crx3&x=id%3D{ext_id}%26uc"
    )


def parse_crx_manifest(crx_path):
    """解析 CRX 文件，提取 manifest.json 的 version 和 name。

    CRX3 格式: Cr24 + version(3) + header_length(uint32 LE) + header + ZIP
    CRX2 格式: Cr24 + version(2) + pub_key_len(uint32) + sig_len(uint32) + pub_key + sig + ZIP
    """
    with open(crx_path, 'rb') as f:
        data = f.read()

    if data[:4] != b'Cr24':
        raise ValueError(f"Invalid CRX magic: {data[:4]}")

    crx_version = struct.unpack('<I', data[4:8])[0]

    if crx_version == 3:
        header_len = struct.unpack('<I', data[8:12])[0]
        zip_start = 12 + header_len
    elif crx_version == 2:
        pub_key_len = struct.unpack('<I', data[8:12])[0]
        sig_len = struct.unpack('<I', data[12:16])[0]
        zip_start = 16 + pub_key_len + sig_len
    else:
        raise ValueError(f"Unsupported CRX version: {crx_version}")

    zf = zipfile.ZipFile(io.BytesIO(data[zip_start:]))

    manifest_path = None
    for name in zf.namelist():
        if name == 'manifest.json':
            manifest_path = name
            break
    if manifest_path is None:
        for name in zf.namelist():
            if name.endswith('manifest.json'):
                manifest_path = name
                break
    if manifest_path is None:
        raise ValueError("manifest.json not found in CRX")

    manifest = json.loads(zf.read(manifest_path))
    return manifest.get('version', ''), manifest.get('name', '')


def download_crx(url, dest_path, timeout=60):
    """下载 CRX 文件到 dest_path（流式写入）"""
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        with open(dest_path, 'wb') as out:
            while True:
                chunk = resp.read(8192)
                if not chunk:
                    break
                out.write(chunk)


def main():
    if not os.path.exists(EXTENSIONS_FILE):
        print(f"ERROR: {EXTENSIONS_FILE} not found")
        return 1

    with open(EXTENSIONS_FILE, 'r', encoding='utf-8') as f:
        config = json.load(f)

    extensions = config.get('extensions', [])
    chrome_version = config.get('chrome_version', '120.0')

    if os.path.exists(VERSIONS_FILE):
        with open(VERSIONS_FILE, 'r', encoding='utf-8') as f:
            versions = json.load(f)
    else:
        versions = {}

    os.makedirs(EXTENSIONS_DIR, exist_ok=True)

    changed = False
    tz = timezone(timedelta(hours=8))
    now = datetime.now(tz).strftime('%Y-%m-%d %H:%M:%S UTC+8')

    for entry in extensions:
        ext_id = extract_id(entry)
        custom_name = ''
        if isinstance(entry, dict):
            custom_name = entry.get('name', '')

        if not ext_id:
            print(f"\nWARNING: Cannot extract ID from: {entry}")
            continue

        url = build_url(ext_id, chrome_version)

        print(f"\n{'=' * 60}")
        print(f"Extension ID: {ext_id}")
        if custom_name:
            print(f"Name: {custom_name}")
        print(f"URL: {url}")

        tmp_path = os.path.join(EXTENSIONS_DIR, f'{ext_id}.crx.tmp')

        try:
            print("Downloading...")
            download_crx(url, tmp_path)
            file_size = os.path.getsize(tmp_path)
            print(f"Downloaded: {file_size} bytes")
        except Exception as e:
            print(f"ERROR: Download failed: {e}")
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            continue

        try:
            new_version, manifest_name = parse_crx_manifest(tmp_path)
            print(f"Version: {new_version}")
            display_name = custom_name or manifest_name or ext_id
            if manifest_name:
                print(f"Name (from manifest): {manifest_name}")
        except Exception as e:
            print(f"ERROR: Parse failed: {e}")
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            continue

        old = versions.get(ext_id, {})
        old_version = old.get('version', '')

        if old_version == new_version:
            print(f"No update (current: {old_version})")
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            continue

        final_path = os.path.join(EXTENSIONS_DIR, f'{ext_id}.crx')
        os.replace(tmp_path, final_path)
        print(f"Updated: {final_path}")

        versions[ext_id] = {
            'name': display_name,
            'version': new_version,
            'update_time': now
        }
        changed = True

    with open(VERSIONS_FILE, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(versions, f, indent=2, ensure_ascii=False)
        f.write('\n')

    print(f"\n{'=' * 60}")
    if changed:
        print("Extensions updated, committing changes.")
    else:
        print("No changes, skipping commit.")

    github_env = os.environ.get('GITHUB_ENV')
    if github_env:
        with open(github_env, 'a') as f:
            f.write(f"extensions_changed={'true' if changed else 'false'}\n")

    return 0


if __name__ == '__main__':
    exit(main())
