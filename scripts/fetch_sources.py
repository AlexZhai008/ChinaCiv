import hashlib
import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from urllib.request import Request, urlopen

URLS = {
    "jiangsu-age.html": "https://tj.jiangsu.gov.cn/art/2021/5/18/art_87707_10691498.html",
    "jiangsu-education.html": "https://tj.jiangsu.gov.cn/art/2021/5/18/art_87707_10691499.html",
    "hubei-age.html": "https://tjj.hubei.gov.cn/tjsj/tjgb/pcgb/wnpc/qrp/202105/t20210526_3560276.shtml",
    "hubei-education.html": "https://tjj.hubei.gov.cn/tjsj/tjgb/pcgb/wnpc/qrp/202105/t20210526_3560295.shtml",
    "nbs-age.html": "https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1901085.html",
    "nbs-education.html": "https://www.stats.gov.cn/xxgk/sjfb/zxfb2020/202105/t20210511_1817201.html",
    "sichuan-age.pdf": "https://tjj.sc.gov.cn/scstjj/rkpcnew/2020/zk/html/fu0104.pdf",
    "sichuan-education.pdf": "https://tjj.sc.gov.cn/scstjj/rkpcnew/2020/zk/html/fu0105.pdf",
    "gdp-2024.pdf": "https://cqck.gov.cn/zwgk_270/fdzdgknr/tjxx_55116/sjfb/tjnj/202605/W020260511617095580150.pdf",
    "guangzhou-age.html": "https://tjj.gz.gov.cn/stats_newtjyw/tjsj/tjgb/glpcgb/content/post_8540187.html",
    "guangzhou-education.html": "https://tjj.gz.gov.cn/stats_newtjyw/tjsj/tjgb/glpcgb/content/post_8540185.html",
    "shenzhen.html": "https://www.sz.gov.cn/zfgb/2021/gb1199/content/post_8806392.html",
    "wuhan-age.html": "https://tjj.wuhan.gov.cn/tjfw/tjgb/202105/t20210528_1707401.shtml",
    "wuhan-education.html": "https://tjj.wuhan.gov.cn/tjfw/tjgb/202105/t20210528_1707414.shtml",
    "hangzhou.html": "https://hangzhou.zjol.com.cn/jrsd/bwzg/202105/t20210518_22542832.shtml",
}

def main():
    root = Path(__file__).parent / "sources"
    root.mkdir(exist_ok=True)
    def fetch(item):
        filename, url = item
        try:
            destination = root / filename
            if destination.exists():
                content = destination.read_bytes()
            else:
                try:
                    with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; ChinaCiv data research)"}), timeout=20) as response:
                        content = response.read()
                except OSError:
                    curl = shutil.which("curl.exe" if __import__("os").name == "nt" else "curl")
                    if not curl:
                        raise
                    content = subprocess.run([curl, "-fsSL", "--max-time", "30", url], check=True,
                                             stdout=subprocess.PIPE).stdout
                if filename.endswith(".pdf") and not content.startswith(b"%PDF-"):
                    raise ValueError("Expected PDF content")
                destination.write_bytes(content)
            print(filename, len(content), flush=True)
            return filename, {"url": url, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest(), "retrieved": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        except Exception as error:
            print(filename, error, flush=True)
            return filename, {"url": url, "error": str(error)}
    with ThreadPoolExecutor(max_workers=8) as pool:
        manifests = dict(pool.map(fetch, URLS.items()))
    (root / "manifest.json").write_text(json.dumps(manifests, indent=2) + "\n")
if __name__ == "__main__":
    main()


