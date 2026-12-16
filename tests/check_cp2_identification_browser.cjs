// CP2-M8: three synchronized panels, baseline event navigation, and real measurements.
const {chromium} = require(process.env.CP2_PLAYWRIGHT_MODULE || 'playwright');
(async () => {
  const browser = await chromium.launch({
    executablePath: process.env.CP2_CHROME_PATH || '/usr/bin/google-chrome',
    headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage']
  });
  try {
    const page = await browser.newPage({viewport: {width: 1600, height: 1100}});
    page.setDefaultTimeout(15000);
    const errors = [], failures = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('response', r => {
      if (r.status() >= 400 && !r.url().endsWith('favicon.ico')) failures.push([r.status(), r.url()]);
    });
    await page.goto(process.env.CP2_REVIEW_URL || 'http://127.0.0.1:8774/', {waitUntil: 'networkidle'});
    const origin = page.url();
    if (!(await page.title()).includes('CP2-M8')) throw Error('Wrong module title');
    await page.waitForFunction(() => window.reviewController && reviewController.getDecodedFrame() === 0);
    if (!(await page.locator('#headline').textContent()).includes('独立候选')) throw Error('Candidate heading missing');
    if (!(await page.locator('#verdict').textContent()).includes('近等价网格点')) throw Error('Identification uncertainty missing');
    if (await page.getByRole('heading', {name: '原基线事件跳转'}).count() !== 1) throw Error('Baseline event ownership unclear');
    const checks = [];
    for (const role of ['ext1', 'ext2']) {
      await page.locator('#camera').selectOption(role);
      await page.locator('[data-event="tip"]').click();
      await page.waitForFunction(r => reviewController.getRole() === r && reviewController.getDecodedFrame() === 250, role);
      await page.locator('#next').click();
      await page.waitForFunction(() => reviewController.getDecodedFrame() === 251);
      await page.locator('#prev').click();
      await page.waitForFunction(() => reviewController.getDecodedFrame() === 250);
      const state = await page.evaluate(() => {
        const v = document.querySelector('video');
        return {role: reviewController.getRole(), width: v.videoWidth, height: v.videoHeight, time: v.currentTime, paused: v.paused};
      });
      if (state.width !== 1920 || state.height !== 424 || !state.paused || Math.abs(state.time - 250 / 30) > .05) throw Error(JSON.stringify(state));
      checks.push(state);
    }
    await page.locator('#zoom').selectOption('2');
    if (await page.locator('video').evaluate(e => e.style.width) !== '200%') throw Error('Zoom failed');
    await page.locator('#zoom').selectOption('1');
    await page.locator('#speed').selectOption('0.5');
    await page.locator('#play').click();
    await page.waitForFunction(() => reviewController.getDecodedFrame() > 252);
    await page.locator('#play').click();
    if (!(await page.locator('video').evaluate(e => e.paused))) throw Error('Pause failed');
    for (const [event, frame] of [['final', 615], ['initial', 0]]) {
      await page.locator(`[data-event="${event}"]`).click();
      await page.waitForFunction(f => reviewController.getDecodedFrame() === f, frame);
      if (!(await page.locator('#pairLabel').textContent()).includes('无真实画面')) throw Error('Unobserved real frame fabricated');
    }
    for (const path of ['identification.json', 'identification_report.json', 'baseline_contact_diagnosis.json', 'real_motion.json', 'README.md']) {
      if (!(await page.request.get(new URL(path, origin).href)).ok()) throw Error('Missing evidence: ' + path);
    }
    if (await page.locator('table').first().locator('tr').count() !== 6) throw Error('Incomplete candidate table');
    await page.locator('[data-event="tip"]').click();
    await page.waitForFunction(() => reviewController.getDecodedFrame() === 250);
    await page.screenshot({path: process.env.CP2_BROWSER_SCREENSHOT || '/tmp/cp2-m8-browser.png', fullPage: true});
    await page.goto(new URL('observations.html', origin).href, {waitUntil: 'networkidle'});
    if (await page.locator('img').count() !== 32) throw Error('Incomplete real observation gallery');
    for (const img of await page.locator('img').all()) {
      await img.scrollIntoViewIfNeeded();
      const shape = await img.evaluate(async e => {await e.decode(); return [e.naturalWidth, e.naturalHeight];});
      if (shape[0] !== 1280 || shape[1] !== 720) throw Error('Observation image is not native resolution');
    }
    if (errors.length || failures.length) throw Error(JSON.stringify({errors, failures}));
    console.log(JSON.stringify({checks, observation_images: 32, errors, failures}, null, 2));
  } finally {await browser.close();}
})().catch(e => {console.error(e); process.exit(1);});
