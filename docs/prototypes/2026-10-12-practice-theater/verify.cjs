// Prototype-only browser checks; no application service or model is contacted.
// Pass the Playwright package directory as the first argument if not on NODE_PATH.
const { chromium } = require(process.argv[2] || 'playwright');
const { pathToFileURL } = require('node:url');
const path = require('node:path');
const fs = require('node:fs');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch({ headless: true, channel: 'chrome' });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1080 }, reducedMotion: 'reduce' });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const screenshots = path.join(__dirname, 'screenshots');
  fs.mkdirSync(screenshots, { recursive: true });
  const url = pathToFileURL(path.join(__dirname, 'index.html')).href;
  const shot = async name => {
    await page.locator('#toast').waitFor({ state: 'hidden', timeout: 5000 });
    return page.screenshot({ path: path.join(screenshots, name + '.png'), fullPage: true, animations: 'disabled' });
  };
  await page.goto(url);
  await page.locator('[data-preview="lobby"]').click();
  await shot('01-lobby-desktop');
  await page.locator('#start').click();
  assert.equal(await page.locator('#submit').isDisabled(), true);
  assert.equal(await page.locator('[data-evidence]').count(), 1);
  await shot('02-investigation-desktop');
  await page.locator('[data-choice="1"]').click();
  await page.locator('#reason').fill('先验证提示词是否是原因。');
  await page.reload();
  assert.equal(await page.locator('#reason').inputValue(), '先验证提示词是否是原因。');
  assert.equal(await page.locator('[data-choice="1"]').getAttribute('aria-pressed'), 'true');
  await page.locator('#hint summary').click();
  await page.locator('#submit').click();
  assert.equal(await page.locator('[data-evidence]').count(), 3);
  await shot('03-consequence-desktop');
  await page.locator('#submit').click();
  await page.locator('[data-choice="0"]').click();
  await page.locator('#submit').click();
  await page.locator('#submit').click();
  await page.locator('[data-choice="0"]').click();
  await page.locator('#reason').fill('过滤套餐与版本；回归免费版、专业版与证据不足三类。');
  await page.locator('#submit').click();
  await page.locator('#submit').click();
  assert.match(await page.locator('.recap-hero').innerText(), /关键边界已覆盖/);
  assert.match(await page.locator('.recap-body').innerText(), /使用过提示/);
  await shot('04-recap-desktop');
  await page.locator('#replay').click();
  assert.equal(await page.locator('#submit').isDisabled(), true);

  // All 27 deterministic paths must finish; no path should dead-end on a poor choice.
  for (let a=0;a<3;a++) for (let b=0;b<3;b++) for (let c=0;c<3;c++) {
    await page.locator('[data-preview="scene"]').click();
    for (const choice of [a,b,c]) {
      await page.locator(`[data-choice="${choice}"]`).click();
      await page.locator('#submit').click();
      await page.locator('#submit').click();
    }
    assert.equal(await page.locator('.trail-item').count(), 3);
    const expected=b===0&&c===0?'关键边界已覆盖':'本次选择已保留';
    assert.match(await page.locator('.recap-hero').innerText(), new RegExp(expected));
  }
  // Text is rendered as text, including after persistence and recap.
  await page.locator('[data-preview="scene"]').click();
  await page.locator('#reason').fill('<img src=x onerror=alert(1)>');
  await page.locator('#leave').click();
  await page.locator('#start').click();
  assert.equal(await page.locator('#reason').inputValue(), '<img src=x onerror=alert(1)>');
  assert.equal(await page.locator('img').count(), 0);

  const layouts=[];
  for (const width of [1440,1024,768,390,360]) {
    await page.setViewportSize({ width, height: 950 });
    for (const screen of ['lobby','scene','recap']) {
      await page.locator(`[data-preview="${screen}"]`).click();
      const overflow=await page.evaluate(() => document.documentElement.scrollWidth>window.innerWidth);
      assert.equal(overflow,false,`${width}px ${screen} overflows`);
      layouts.push(`${width}:${screen}`);
      if(width===390) await shot(`0${screen==='lobby'?5:screen==='scene'?6:7}-${screen}-mobile`);
    }
  }
  await page.locator('#menu').click();
  assert.equal(await page.locator('#menu').getAttribute('aria-expanded'),'true');
  await page.locator('[data-preview="scene"]').click();
  await page.locator('[data-choice="0"]').focus();
  await page.keyboard.press('Enter');
  assert.equal(await page.locator('[data-choice="0"]').getAttribute('aria-pressed'),'true');
  await page.locator('#submit').focus();
  await page.keyboard.press('Enter');
  assert.equal(await page.locator('.outcome').count(),1);
  await page.locator('[data-preview="lobby"]').click();
  const animation=await page.locator('.file-stack').evaluate(el=>getComputedStyle(el).animationName);
  assert.equal(animation,'none');
  await page.emulateMedia({ reducedMotion:'no-preference' });
  assert.equal(await page.locator('.file-stack').evaluate(el=>getComputedStyle(el).animationName),'float');
  await page.locator('#motion').click();
  assert.equal(await page.locator('.file-stack').evaluate(el=>getComputedStyle(el).animationName),'none');
  assert.deepEqual(errors,[]);
  const report={ exitCode:0, checked:'27 story paths; draft reload/resume; hint records; keyboard actions; motion controls; no page errors',layouts,screenshots:7 };
  fs.writeFileSync(path.join(__dirname,'verification.json'), JSON.stringify(report,null,2)+'\n');
  console.log(JSON.stringify(report));
  await browser.close();
})().catch(error=>{console.error(error);process.exit(1);});
