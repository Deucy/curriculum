/* End-to-end checks for the Time Budget app. See test/README.md to run. */
const { chromium } = require('playwright');
const path = require('path');
const URL = 'file://' + path.join(__dirname, '..', 'index.html');

const errors = [];
let pass = 0, fail = 0;
function check(name, cond, extra) {
  if (cond) { pass++; console.log('  PASS  ' + name); }
  else { fail++; console.log('  FAIL  ' + name + (extra ? '  → ' + extra : '')); }
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.on('pageerror', e => errors.push('PAGEERROR: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push('CONSOLE: ' + m.text()); });

  await page.goto(URL);
  page.on('dialog', d => d.accept());

  // 1. empty state
  check('empty state shown', await page.locator('text=Nothing tracked yet').isVisible());

  // 2. sample data
  await page.click('[data-action="load-sample"]');
  await page.waitForTimeout(300);
  check('dashboard stats render', await page.locator('.grid-stats .stat').count() === 4);
  const alertCount = await page.locator('.alerts .alert').count();
  check('alerts generated from sample data', alertCount >= 2, 'count=' + alertCount);
  check('overdue task surfaced', (await page.locator('.alert.danger').first().innerText()).includes('Homepage wireframes'));
  check('nav badge shows count', await page.locator('#nav-alert-count').isVisible());

  // 3. projects list
  await page.click('[data-nav="projects"]');
  await page.waitForTimeout(200);
  check('two project cards', await page.locator('.grid-projects > .card').count() === 2);
  const cardText = await page.locator('.grid-projects > .card').first().innerText();
  check('project card shows pace guidance', /\/day/.test(cardText), cardText.replace(/\n/g, ' | '));

  // 4. project detail
  await page.locator('.grid-projects > .card').first().click();
  await page.waitForTimeout(250);
  check('budget panel present', await page.getByRole('heading', { name: 'Time budget' }).isVisible());
  const budgetStats = await page.locator('.card .grid-stats .stat').allInnerTexts();
  check('pace needed computed', budgetStats.join(' ').includes('/day'), budgetStats.join(' | '));

  // 5. timer start
  await page.locator('[data-action="start-timer"]').first().click();
  await page.waitForTimeout(400);
  check('timer bar appears', await page.locator('#timerbar').isVisible());
  const t0 = await page.locator('[data-live-clock]').innerText();
  await page.waitForTimeout(2200);
  const t1 = await page.locator('[data-live-clock]').innerText();
  check('clock ticks', t0 !== t1, t0 + ' -> ' + t1);
  check('document title tracks timer', (await page.title()).includes('Time Budget') && /\d/.test(await page.title()));

  // 6. short entry is discarded
  await page.click('[data-action="stop-timer"]');
  await page.waitForTimeout(300);
  check('sub-5s entry discarded', (await page.locator('#toast').innerText()).includes('discarded'));

  // 7. real timed entry
  await page.locator('[data-action="start-timer"]').first().click();
  await page.waitForTimeout(6200);
  await page.click('[data-action="stop-timer"]');
  await page.waitForTimeout(300);
  check('timed entry logged', (await page.locator('#toast').innerText()).includes('Logged'));
  check('timer bar hidden after stop', await page.locator('#timerbar').isHidden());

  // 8. manual time entry
  await page.locator('[data-action="add-entry"]').first().click();
  await page.waitForTimeout(200);
  check('log-time dialog opens', await page.locator('dialog[open]').isVisible());
  await page.fill('#f-hours', '2.5');
  await page.fill('#f-note', 'Manual catch-up entry');
  await page.locator('dialog button[type="submit"]').click();
  await page.waitForTimeout(300);
  check('manual entry toast', (await page.locator('#toast').innerText()).includes('Logged 2h 30m'), await page.locator('#toast').innerText());

  // 9. time log view
  await page.click('[data-nav="log"]');
  await page.waitForTimeout(250);
  const logGroups = await page.locator('.view > .card').count();
  check('log grouped by day', logGroups >= 3, 'groups=' + logGroups);
  check('note shown in log', (await page.locator('.view').innerText()).includes('Manual catch-up entry'));

  // 10. create a project
  await page.click('[data-nav="projects"]');
  await page.waitForTimeout(200);
  await page.click('[data-action="new-project"]');
  await page.fill('#f-name', 'Client onboarding');
  await page.fill('#f-estimateH', '12');
  await page.fill('#f-dueDate', '2026-09-18');
  await page.locator('dialog button[type="submit"]').click();
  await page.waitForTimeout(300);
  check('project created', await page.locator('.grid-projects > .card').count() === 3);

  // 11. create a task on it
  await page.click('[data-action="new-task"]');
  await page.waitForTimeout(200);
  await page.fill('#f-title', 'Kickoff call prep');
  await page.selectOption('#f-projectId', { label: 'Client onboarding' });
  await page.fill('#f-estimateH', '2');
  await page.fill('#f-dueDate', '2026-09-10');
  await page.locator('dialog button[type="submit"]').click();
  await page.waitForTimeout(300);

  await page.click('[data-nav="dashboard"]');
  await page.waitForTimeout(250);
  check('new task appears in Up next', (await page.locator('.view').innerText()).includes('Kickoff call prep'));
  check('due-tomorrow task raises a warning', (await page.locator('.alerts').innerText()).includes('Kickoff call prep'));

  // 12. complete a task
  const openBefore = await page.locator('.list .row input[type=checkbox]').count();
  const doneTitle = await page.locator('.list .row .title').first().innerText();
  await page.locator('.list .row input[type=checkbox]').first().click();
  await page.waitForTimeout(400);
  const openAfter = await page.locator('.list .row input[type=checkbox]').count();
  check('completing removes it from Up next', openAfter === openBefore - 1, openBefore + ' -> ' + openAfter);
  const doneCount = await page.evaluate(() => JSON.parse(localStorage.getItem('timeBudget.v1')).tasks.filter(t => t.done).length);
  check('exactly one extra task marked done (no double-toggle)', doneCount === 2, 'done=' + doneCount);

  // completed task moves to the project's Completed section
  await page.click('[data-nav="projects"]');
  await page.waitForTimeout(200);
  await page.locator('.grid-projects > .card').first().click();
  await page.waitForTimeout(250);
  check('completed section lists the finished task', (await page.locator('.view').innerText()).includes('Completed ('), doneTitle);

  // 12b. delete a task, and its logged time with it
  await page.click('[data-nav="projects"]');
  await page.waitForTimeout(200);
  await page.locator('.grid-projects > .card').first().click();
  await page.waitForTimeout(250);
  const beforeDel = await page.evaluate(() => {
    const s = JSON.parse(localStorage.getItem('timeBudget.v1'));
    return { tasks: s.tasks.length, entries: s.entries.length };
  });
  await page.locator('[data-action="edit-task"]').first().click();
  await page.waitForTimeout(200);
  check('edit dialog offers Delete', await page.locator('dialog [data-action="delete-task"]').isVisible());
  await page.locator('dialog [data-action="delete-task"]').click();
  await page.waitForTimeout(400);
  const afterDel = await page.evaluate(() => {
    const s = JSON.parse(localStorage.getItem('timeBudget.v1'));
    return { tasks: s.tasks.length, entries: s.entries.length };
  });
  check('task removed', afterDel.tasks === beforeDel.tasks - 1, JSON.stringify(afterDel));
  check('its time entries removed too (no orphans)', afterDel.entries < beforeDel.entries);
  check('dialog closed after delete', await page.locator('dialog[open]').count() === 0);
  const orphans = await page.evaluate(() => {
    const s = JSON.parse(localStorage.getItem('timeBudget.v1'));
    const ids = new Set(s.tasks.map(t => t.id));
    return s.entries.filter(e => !ids.has(e.taskId)).length;
  });
  check('no orphaned entries anywhere', orphans === 0, 'orphans=' + orphans);

  // 13. persistence across reload
  const before = await page.evaluate(() => JSON.parse(localStorage.getItem('timeBudget.v1')));
  await page.reload();
  await page.waitForTimeout(400);
  const after = await page.evaluate(() => JSON.parse(localStorage.getItem('timeBudget.v1')));
  check('state persists across reload', JSON.stringify(before) === JSON.stringify(after));
  check('projects still rendered after reload', (await page.locator('.view').innerText()).length > 50);

  // 14. dark mode render
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto(URL + '#/projects');
  await page.waitForTimeout(300);

  // 15. mobile layout
  await page.setViewportSize({ width: 390, height: 780 });
  await page.emulateMedia({ colorScheme: 'light' });
  await page.goto(URL + '#/dashboard');
  await page.waitForTimeout(300);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  check('no horizontal overflow on mobile', !overflow);

  console.log('\nJS errors:', errors.length ? errors : 'none');
  console.log('RESULT: ' + pass + ' passed, ' + fail + ' failed');
  await browser.close();
  process.exit(fail || errors.length ? 1 : 0);
})();
