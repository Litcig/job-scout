// 공고 첨부파일(공고문·과업지시서 등) 내려받기.
// 사용: node tools/download_attachments.js <공고 링크> <저장 폴더>
// - 나라장터: 화면의 첨부파일 상자(RAON K)에서 전체 파일을 한 번에(zip) 받습니다.
// - 그 밖의 사이트: 공고 화면에서 파일 이름(.hwp/.pdf 등)이 적힌 링크를 하나씩 눌러 받습니다.
// 결과: 저장 폴더에 파일, 마지막 줄에 JSON 요약 {"saved":[...], "error":...}
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const FILE_RE = /([^\n]*?\.(hwp|hwpx|pdf|zip|docx?|xlsx?|pptx?))(?=\s|\(|$)/i;
const fileName = t => { const m = t.match(FILE_RE); return m ? m[1].trim() : ''; };
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36';
const safe = s => s.replace(/[\/\\:*?"<>|\n\r\t]/g, '_').replace(/^\s+|\s+$/g, '').slice(0, 150);

async function g2b(page, outDir, saved) {
  let id = null;
  for (let i = 0; i < 25 && !id; i++) {
    await page.waitForTimeout(1500);
    id = await page.evaluate(() => {
      const R = window.RAONKUPLOAD;
      if (!R || !R.RAONKMULTIPLEID) return null;
      return R.RAONKMULTIPLEID.find(u => R.GetTotalFileCount(u) > 0) || null;
    }).catch(() => null);
  }
  if (!id) throw new Error('첨부파일 없음 또는 화면을 열지 못함');
  const names = await page.evaluate(u => (RAONKUPLOAD.GetListInfo('array', u).webFile || []).map(f => f.originalName), id);
  const [dl] = await Promise.all([
    page.waitForEvent('download', { timeout: 120000 }),
    page.evaluate(u => RAONKUPLOAD.DownloadAllFile(u), id),
  ]);
  const name = names.length === 1 ? names[0] : 'files.zip';
  const p = path.join(outDir, safe(name));
  await dl.saveAs(p);
  saved.push(p);
}

async function generic(page, outDir, saved) {
  await page.waitForTimeout(2500);
  const seen = new Set();
  for (const frame of page.frames()) {
    const links = frame.locator('a, button');
    const n = await links.count().catch(() => 0);
    for (let i = 0; i < n; i++) {
      const el = links.nth(i);
      const title = ((await el.getAttribute('title').catch(() => '')) || '').replace(/^\[첨부파일\]\s*/, '');
      const own = ((await el.innerText().catch(() => '')) || '').trim();
      let text = fileName(own) || fileName(title);
      if (!text && /^(다운로드|내려받기|download)$/i.test(own)) {
        // 'K-스타트업'처럼 파일 이름과 '다운로드' 버튼이 따로 있는 화면: 가까운 윗칸에서 파일 이름을 찾습니다.
        text = fileName(await el.evaluate(e => {
          for (let x = e.parentElement, i = 0; x && i < 6; x = x.parentElement, i++) {
            const t = x.querySelector('[title]');
            if (t && /\.(hwp|hwpx|pdf|zip|docx?|xlsx?|pptx?)/i.test(t.title)) return t.title.replace(/^\[첨부파일\]\s*/, '');
          }
          return '';
        }).catch(() => '') || '');
      }
      if (!text || seen.has(text)) continue;
      try {
        const [dl] = await Promise.all([
          page.waitForEvent('download', { timeout: 20000 }),
          el.click({ force: true }),
        ]);
        const suggested = dl.suggestedFilename() || 'file';
        // 사이트가 알려주는 파일 이름은 한글이 깨지는 경우가 있어, 화면에 보이는 이름을 먼저 씁니다.
        const p = path.join(outDir, safe(text || suggested));
        if (saved.includes(p)) { seen.add(text); continue; }
        await dl.saveAs(p);
        saved.push(p);
        seen.add(text);  // 받은 뒤에만 기록(같은 이름의 미리보기 링크가 먼저 나와도 진짜 링크를 놓치지 않게)
      } catch (e) {
        // 파일 이름이 아니라 미리보기 링크일 수 있음: 다음 링크로
      }
    }
  }
  if (!saved.length) {
    // 파일 이름이 안 보이고 '다운로드' 버튼만 있는 화면
    const btns = page.locator('a:has-text("다운로드"), button:has-text("다운로드")');
    const n = await btns.count();
    for (let i = 0; i < n; i++) {
      try {
        const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 45000 }), btns.nth(i).click({ force: true })]);
        const p = path.join(outDir, safe(dl.suggestedFilename() || `file${i}`));
        await dl.saveAs(p);
        saved.push(p);
      } catch (e) { /* 다음 */ }
    }
  }
}

(async () => {
  const [url, outDir] = process.argv.slice(2);
  fs.mkdirSync(outDir, { recursive: true });
  const saved = [];
  let error = null;
  const browser = await chromium.launch();
  try {
    const ctx = await browser.newContext({ acceptDownloads: true, userAgent: UA, locale: 'ko-KR' });
    const page = await ctx.newPage();
    page.on('dialog', d => d.dismiss().catch(() => {}));
    await page.goto(url, { waitUntil: 'networkidle', timeout: 90000 }).catch(() => {});
    if (/g2b\.go\.kr/.test(url)) await g2b(page, outDir, saved);
    else await generic(page, outDir, saved);
  } catch (e) {
    error = e.message.split('\n')[0];
  }
  await browser.close();
  console.log(JSON.stringify({ saved, error }));
})();
