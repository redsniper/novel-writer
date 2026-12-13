#!/usr/bin/env node
/**
 * End-to-end Electron blackbox with the deterministic fake model.
 * Creates a project, walks all seven stages, accepts proofreading and saves an
 * EPUB through the real preload/IPC save path. All runtime files stay under
 * .temp/blackbox/.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');

const ROOT = path.resolve(__dirname, '..');
const DESKTOP = path.join(ROOT, 'desktop');
const desktopRequire = createRequire(path.join(DESKTOP, 'package.json'));
const { _electron: electron } = desktopRequire('playwright-core');
const electronPath = desktopRequire('electron');

const RUN = path.join(ROOT, '.temp', 'blackbox');
const SCREENS = path.join(RUN, 'screens');
const DATA = path.join(RUN, 'sessions');
const PROFILE = path.join(RUN, 'profile');
const LOGS = path.join(RUN, 'logs');
const EXPORT_TARGET = path.join(RUN, 'export', 'blackbox.epub');

function reset() {
  fs.rmSync(RUN, { recursive: true, force: true });
  for (const dir of [SCREENS, DATA, PROFILE, LOGS, path.dirname(EXPORT_TARGET)]) {
    fs.mkdirSync(dir, { recursive: true });
  }
}

async function main() {
  reset();
  const app = await electron.launch({
    executablePath: electronPath,
    args: [DESKTOP, '--no-sandbox', '--disable-gpu'],
    cwd: ROOT,
    env: {
      ...process.env,
      NOVEL_WRITER_FAKE_LLM: '1',
      NOVEL_WRITER_DATA_DIR: DATA,
      NOVEL_WRITER_LOG_DIR: LOGS,
      NOVEL_WRITER_PROFILE_DIR: PROFILE,
    },
    timeout: 120000,
  });
  const page = await app.firstWindow({ timeout: 60000 });
  const pageErrors = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));
  page.on('console', (message) => {
    if (message.type() === 'error' && !message.text().includes('status of 404')) {
      console.error('console error:', message.text());
    }
  });

  const wait = (ms) => page.waitForTimeout(ms);
  const shot = (name) => page.screenshot({ path: path.join(SCREENS, name) });
  async function click(name, exact = false) {
    const button = page.getByRole('button', { name, exact }).first();
    await button.waitFor({ state: 'visible', timeout: 15000 });
    await button.click();
  }
  async function hasText(text, timeout = 15000) {
    await page.waitForFunction(
      (value) => document.body.innerText.includes(value),
      text,
      { timeout },
    );
  }

  try {
    await wait(1600);
    await click('新建长篇');
    await page
      .locator('.new-project textarea')
      .first()
      .fill('一座被海雾包围的港城，替亡母整理旧邮局的女儿，发现一封写给自己的未来来信。');
    await click('建立书桌');
    await wait(1100);

    const compose = page.locator('.compose-box textarea');
    await compose.fill('我想要约一万二千字、六章的悬疑故事，第三人称限知，成年读者。');
    await compose.press('Enter');
    await wait(2200);
    assert.match(await page.locator('.workspace-title__name').innerText(), /雾港|长篇/);
    await shot('01-ideas.png');

    // Token ledger: the intake call must be visible and open from the title bar.
    assert.notEqual(
      (await page.locator('.usage-chip__text strong').innerText()).trim(),
      '—',
    );
    await click('查看本书 Token 用量');
    await hasText('本书用量');
    await hasText('按阶段');
    await hasText('需求梳理');
    await shot('01b-usage.png');
    await page.locator('.modal').getByRole('button', { name: '关闭' }).last().click();
    await wait(350);

    // Optional writing guidance: the dialog must be usable and persist counts.
    await click('写作约束', true);
    await page
      .getByPlaceholder('例如：不禁、仿佛、深深地')
      .fill('命运的齿轮');
    await page.getByRole('button', { name: '添加', exact: true }).first().click();
    await click('添加参考样本');
    await page.getByPlaceholder(/适用场景/).fill('雨夜对峙');
    await page
      .getByPlaceholder(/粘贴一段/)
      .fill('雨从站台边缘斜进来，他把伞收了一半，没有看她。');
    await shot('00-guidance.png');
    await click('保存约束');
    await wait(900);
    await hasText('写作约束 · 2');

    await click('保存并确认');
    await wait(900);
    await click('生成故事梗概');
    await hasText('叙事与笔法');
    await shot('02-overview.png');
    await click('确认并设计人物');
    await wait(700);
    await click('设计主要人物');
    await hasText('人物卡');
    await shot('03-characters.png');
    await click('确认并拆章纲');
    await wait(700);
    await click('生成五幕章纲');
    await hasText('伏笔与回收');
    await shot('04-outline.png');
    await click('确认并开始写');
    await wait(700);

    for (let index = 0; index < 6; index += 1) {
      await click('写下一章');
      await wait(1400);
    }
    await hasText('全部章节已有初稿');
    await shot('05-chapters.png');
    await click('确认正文并校对');
    await wait(800);
    await click('开始全书审计');
    await wait(1800);
    await shot('06-audit.png');

    for (let index = 0; index < 6; index += 1) {
      await click('校对本章', true);
      await wait(1300);
      await click('接受修订');
      await wait(800);
      if (index < 5) {
        await page.locator('.proof-nav__item').nth(index + 1).click();
        await wait(500);
      }
    }
    await hasText('所有章节都已接受校对稿');
    await shot('07-proofread.png');
    await click('确认校对并付梓');
    await wait(900);
    await hasText('导出 EPUB 并保存');
    await shot('08-publish.png');

    await app.evaluate(async ({ dialog }, filePath) => {
      dialog.showSaveDialog = async () => ({ canceled: false, filePath });
    }, EXPORT_TARGET);
    await click('导出 EPUB 并保存');
    await wait(2500);
    assert.ok(fs.existsSync(EXPORT_TARGET), 'EPUB was not copied to the chosen path');
    assert.ok(fs.statSync(EXPORT_TARGET).size > 5000, 'EPUB is suspiciously small');
    await hasText('已付梓');
    await shot('09-published.png');

    await click('回到书桌');
    await wait(900);
    assert.match(await page.locator('body').innerText(), /雾港来信/);
    await shot('10-library.png');

    assert.deepEqual(pageErrors, [], `page errors: ${pageErrors.join('; ')}`);
    console.log('PASS: Electron blackbox — all stages, proofread, EPUB save, library resume');
    console.log(`screens: ${SCREENS}`);
  } catch (error) {
    await shot('failure.png').catch(() => {});
    console.error('FAIL:', error);
    console.error((await page.locator('body').innerText()).slice(0, 2400));
    process.exitCode = 1;
  } finally {
    await app.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
