const assert = require('assert').strict;
const os = require('os');
const path = require('path');

function sampleResponse(request, empty = false) {
  const table = (refId, rows) => rows.map(({Value, ...labels}) => ({schema: {refId, meta: {type: 'numeric-multi', typeVersion: [0, 1], custom: {resultType: 'vector'}}, fields: [
    {name: 'Time', type: 'time'}, {name: 'Value', type: 'number', labels},
  ]}, data: {values: [[Date.now()], [Value]]}}));
  const stat = (query, Value) => [{schema: {refId: query.refId, meta: {type: 'numeric-multi', typeVersion: [0, 1], custom: {resultType: 'vector'}}, fields: [
    {name: 'Time', type: 'time'}, {name: 'Value', type: 'number', labels: {}, config: {displayNameFromDS: query.legendFormat}},
  ]}, data: {values: [[Date.now()], [Value]]}}];
  const timeSeries = (query, valueAt) => {
    const start = Number(request.from), end = Number(request.to), step = Math.max(query.intervalMs || 60000, 60000);
    const count = Math.floor((end - start) / step) + 1;
    return [{schema: {refId: query.refId, meta: {type: 'timeseries-multi', typeVersion: [0, 1], custom: {resultType: 'matrix'}}, fields: [
      {name: 'Time', type: 'time', config: {interval: step}},
      {name: 'Value', type: 'number', labels: {}, config: {displayNameFromDS: query.legendFormat}},
    ]}, data: {values: [Array.from({length: count}, (_, index) => start + index * step),
      Array.from({length: count}, (_, index) => valueAt(index, step))]}}];
  };
  const quickResources = new Map([
    ['CPU busy', 42], ['System load', 35], ['CPU cores', 4], ['Uptime', 86400],
    ['RAM used', 62], ['RAM total', 8 * 1024 ** 3], ['Swap used', 12], ['Swap total', 2 * 1024 ** 3],
    ['Root used', 54], ['Root total', 80 * 1024 ** 3],
    ['CPU', 0.02], ['Mem', 0.01], ['I/O', 0.03], ['IRQ', 0.005],
  ]);
  const labels = index => ({alertname: 'ContainerWithoutMemoryLimit', severity: index === 0 ? 'critical' : 'warning', demo: 'sample', container_label_com_docker_compose_project: `sample-project-${index}-stage`, container_label_com_docker_compose_service: 'backend', container_label_com_docker_compose_container_number: '1', name: `sample-project-${index}-stage-backend-1`});
    const results = {};
    const pending = [];
    for (const query of request.queries || []) {
      const expression = query.expr || '';
      let frames;
      if (query.instant && quickResources.has(query.legendFormat)) {
        frames = stat(query, quickResources.get(query.legendFormat));
      } else if (/bot_chat_human_messages_total|bot_replies_acknowledged_total/.test(expression)) {
        const human = expression.includes('bot_chat_human_messages_total');
        frames = empty ? [] : query.instant ? stat(query, human ? 250000 : 5000)
          : timeSeries(query, (index, step) => Math.round((human ? 120 + 70 * (1 + Math.sin(index / 4))
            : 1 + 3 * (1 + Math.sin(index / 5))) * step / 60000));
      } else if (query.range && ['CPU / host', 'RAM / host'].includes(query.legendFormat)) {
        frames = empty ? [] : timeSeries(query, index => query.legendFormat === 'CPU / host'
          ? 12 + 6 * Math.sin(index / 5) : 40 + 3 * Math.sin(index / 8));
      } else if (query.instant && query.format === 'table' && expression.includes('container_label_com_docker_compose_project=~".*-prod"')) {
        const projects = ['sinair-llm-bot-prod', 'fullstack-starter-prod', 'gentool-data-viewer-prod', 'artist-insight-service-prod'];
        const values = query.refId === 'A' ? [1.8, 0.9, 0.4, 0.2].map(value => value * 1024 ** 3)
          : query.refId === 'B' ? [8, 4, 2, 1] : [22.5, 11.25, 5, 2.5];
        frames = empty ? [] : table(query.refId, projects.map((project, index) => ({
          container_label_com_docker_compose_project: project, Value: values[index],
        })));
      } else if (query.instant && query.format === 'table' && expression.includes('container_label_com_docker_compose_project')
        && /container_memory_working_set_bytes|container_spec_memory_limit_bytes|container_cpu_usage_seconds_total/.test(expression)) {
        const project = expression.match(/container_label_com_docker_compose_project=~?"([^"]+)"/)[1];
        frames = empty ? [] : table(query.refId, Array.from({length: 14}, (_, index) => ({
          name: `${project}-worker-${index}`,
          Value: query.refId === 'A' ? (128 + index * 48) * 1024 ** 2 : query.refId === 'B' ? (index + 1) * 0.2
            : query.refId === 'C' ? (index % 4 === 0 ? 0 : 1024 ** 3) : (index % 4 === 0 ? null : 100 * (128 + index * 48) / 1024),
        })));
      } else if (expression.startsWith('ALERTS{')) {
        if (empty) frames = [];
        else if (query.instant) frames = table(query.refId, Array.from({length: 24}, (_, index) => ({...labels(index), Value: 1})));
        else {
          const start = Number(request.from), end = Number(request.to), step = query.intervalMs || 60000;
          const samples = Math.floor((end - start) / step) + 1;
          frames = Array.from({length: 24}, (_, index) => ({schema: {refId: query.refId, meta: {type: 'timeseries-multi', typeVersion: [0, 1], custom: {resultType: 'matrix'}}, fields: [
            {name: 'Time', type: 'time', config: {interval: step}},
            {name: 'Value', type: 'number', labels: labels(index)},
          ]}, data: {values: [Array.from({length: samples}, (_, time) => start + time * step), Array.from({length: samples}, (_, time) => Math.floor(time / 30) % 5 === 2 ? null : 1)]}}));
        }
      } else if (expression.includes('node_filesystem_')) {
        frames = empty ? [] : table(query.refId, Array.from({length: 12}, (_, index) => ({mountpoint: `/data/project-${index}`, Value: query.refId === 'A' ? 1073741824 * (index + 1) : 65})));
      } else if (expression.includes('prodenv_health_container_')) {
        frames = empty ? [] : table(query.refId, Array.from({length: 14}, (_, index) => ({name: `fullstack-starter-prod-worker-${index}`, Value: query.refId === 'D' ? 0 : 1})));
      }
      if (frames) results[query.refId] = {status: 200, frames};
      else pending.push(query);
    }
    return {results, pending};
}

module.exports = async function checkMonitoringLayout(page, origin) {
  const reports = [];
  let empty = false;
  const intercept = async route => {
    const request = route.request().postDataJSON();
    const {results, pending} = sampleResponse(request, empty);
    if (pending.length) {
      const response = await route.fetch({postData: JSON.stringify({...request, queries: pending})});
      Object.assign(results, (await response.json()).results);
    }
    await route.fulfill({json: {results}});
  };
  await page.route('**/api/ds/query*', intercept);
  const panel = id => page.locator(`[data-griditem-key="grid-item-${id}"]`);
  const inspect = async (id, selector, count) => {
    await panel(id).scrollIntoViewIfNeeded();
    try {
      await page.waitForFunction(({id, selector, count}) => document.querySelectorAll(`[data-griditem-key="grid-item-${id}"] ${selector}`).length === count, {id, selector, count});
    } catch (error) {
      throw new Error(`Panel ${id}: ${await panel(id).innerText()}; ${error.message}`);
    }
    await page.waitForFunction(id => {
      const element = document.querySelector(`[data-griditem-key="grid-item-${id}"]`);
      const content = element.querySelector('.alert-history,.alert-list,.health-grid,.health-empty,.container-pairs,.container-empty');
      return content && content.getBoundingClientRect().bottom <= element.getBoundingClientRect().bottom;
    }, id);
    return panel(id).evaluate(element => {
      const bounds = element.getBoundingClientRect();
      const horizontalOverflow = element.scrollWidth > element.clientWidth + 2;
      const scrollbars = Array.from(element.querySelectorAll('*')).filter(child => ['auto', 'scroll'].includes(getComputedStyle(child).overflowY) && child.clientHeight > 0 && child.scrollHeight > child.clientHeight + 2).map(child => child.className);
      const overlap = Array.from(element.parentElement.children).filter(sibling => sibling !== element && sibling.classList.contains('react-grid-item')).some(sibling => {
        const other = sibling.getBoundingClientRect();
        return bounds.left < other.right - 2 && bounds.right > other.left + 2 && bounds.top < other.bottom - 2 && bounds.bottom > other.top + 2;
      });
      return {height: Math.round(bounds.height), scrollbars, overlap, horizontalOverflow};
    });
  };
  try {
    for (const width of [1440, 1024, 360, 320]) {
      await page.setViewportSize({width, height: 960});
      await page.goto(`${origin}/d/mobile-server?from=now-24h&to=now`);
      for (const [id, labels] of Object.entries({
        5: ['CPU cores', 'RAM total', 'Swap total', 'Root size', 'Uptime'],
        24: ['CPU', 'Mem', 'I/O', 'IRQ'],
      })) {
        await panel(id).scrollIntoViewIfNeeded();
        await page.waitForFunction(({id, label}) => document.querySelector(`[data-griditem-key="grid-item-${id}"]`)?.innerText.includes(label), {id, label: labels[0]});
        const text = await panel(id).innerText();
        for (const label of labels) assert(text.includes(label), `Panel ${id} must show ${label}`);
        const overflow = await panel(id).evaluate(element => ({
          horizontal: element.scrollWidth > element.clientWidth + 2,
          vertical: element.scrollHeight > element.clientHeight + 2,
          nested: Array.from(element.querySelectorAll('*')).some(child => ['auto', 'scroll'].includes(getComputedStyle(child).overflowY) && child.clientHeight > 0 && child.scrollHeight > child.clientHeight + 2),
        }));
        assert.deepEqual(overflow, {horizontal: false, vertical: false, nested: false});
        if (Number(id) === 5) {
          const clipped = await panel(id).locator('.quick-resources dt,.quick-resources dd').evaluateAll(elements => elements
            .filter(element => element.scrollWidth > element.clientWidth + 1 || element.scrollHeight > element.clientHeight + 1)
            .map(element => element.textContent));
          assert.deepEqual(clipped, [], 'Host details labels and values must be fully visible');
          await panel(id).screenshot({path: path.join(os.tmpdir(), `monitoring-host-details-${width}.png`)});
        }
      }
      for (const id of [40, 41, 42, 43, 44]) {
        await panel(id).scrollIntoViewIfNeeded();
        assert((await panel(id).innerText()).includes('%'), `Gauge ${id} must show a percentage`);
        const clipped = await panel(id).locator('h2').evaluate(element => {
          const title = element.getBoundingClientRect();
          const panel = element.closest('.react-grid-item').getBoundingClientRect();
          return element.scrollWidth > element.clientWidth + 1 || element.scrollHeight > element.clientHeight + 1
            || title.top < panel.top || title.bottom > panel.bottom;
        });
        assert(!clipped, `Gauge ${id} heading must be fully visible`);
      }
      const firing = await inspect(7, '.alert-item', 24);
      assert((await panel(7).innerText()).includes('sample-project-23-stage-backend-1'));
      const history = await inspect(9, '.alert-item', 24);
      assert((await panel(9).innerText()).includes('sample-project-23-stage'));
      assert.equal(await panel(9).locator('.alert-axis').count(), 1);
      assert(history.height < (width >= 1000 ? 1800 : 3200), 'Alert history must stay compact while showing all 24 identities');
      await panel(9).screenshot({path: path.join(os.tmpdir(), `monitoring-alerts-${width}.png`)});
      const filesystems = await inspect(11, '.health-grid article', 12);
      await panel(11).screenshot({path: path.join(os.tmpdir(), `monitoring-filesystems-${width}.png`)});
      assert.deepEqual(firing.scrollbars, []);
      assert.deepEqual(history.scrollbars, []);
      assert.deepEqual(filesystems.scrollbars, []);
      assert(!firing.overlap && !history.overlap && !filesystems.overlap, 'Expanded panels must not overlap');
      assert(!firing.horizontalOverflow && !history.horizontalOverflow && !filesystems.horizontalOverflow);
      for (const dashboard of ['mobile-project', 'mobile-overview']) {
        await page.goto(`${origin}/d/${dashboard}?var-project=fullstack-starter-prod`);
        const containers = await inspect(dashboard === 'mobile-project' ? 5 : 16, '.container-card', 14);
        assert.deepEqual(containers.scrollbars, []);
        assert(!containers.overlap);
        assert(!containers.horizontalOverflow);
        await panel(dashboard === 'mobile-project' ? 5 : 16).screenshot({path: path.join(os.tmpdir(), `monitoring-${dashboard}-containers-${width}.png`)});
        await page.locator(`[data-griditem-key="panel-${dashboard === 'mobile-project' ? 6 : 9}"]`).scrollIntoViewIfNeeded();
        await page.getByText('Diagnostics', {exact: true}).click();
        const health = await inspect(40, '.health-grid article', 14);
        assert.deepEqual(health.scrollbars, []);
        assert(!health.overlap);
        assert(!health.horizontalOverflow);
        await panel(40).screenshot({path: path.join(os.tmpdir(), `monitoring-${dashboard}-health-${width}.png`)});
        reports.push({width, dashboard, containers, health});
      }
      reports.push({width, firing, history, filesystems});
    }
    empty = true;
    await page.goto(`${origin}/d/mobile-server`);
    const emptyHistory = await inspect(9, '.alert-history', 1);
    assert((await panel(9).innerText()).includes('No firing samples returned'));
    assert.deepEqual(emptyHistory.scrollbars, []);
    return reports;
  } finally {
    await page.unrouteAll({behavior: 'wait'});
  }
};

if (require.main === module) {
  const http = require('http');
  const upstream = new URL(process.env.MONITORING_PREVIEW_UPSTREAM || 'http://127.0.0.1:32774');
  const server = http.createServer(async (request, response) => {
    try {
      const url = new URL(request.url, upstream);
      const chunks = [];
      for await (const chunk of request) chunks.push(chunk);
      const body = Buffer.concat(chunks);
      const headers = {...request.headers, host: upstream.host, origin: upstream.origin};
      delete headers['content-length'];
      delete headers['accept-encoding'];
      const query = url.pathname === '/api/ds/query' ? JSON.parse(body.toString()) : null;
      const sample = query && sampleResponse(query);
      if (sample && !sample.pending.length) {
        response.writeHead(200, {'Content-Type': 'application/json', 'Cache-Control': 'no-store'});
        response.end(JSON.stringify({results: sample.results}));
        return;
      }
      const result = await fetch(url, {
        method: request.method, headers, redirect: 'manual',
        body: ['GET', 'HEAD'].includes(request.method) ? undefined : sample ? JSON.stringify({...query, queries: sample.pending}) : body,
      });
      const outputHeaders = Object.fromEntries(result.headers);
      const cookies = result.headers.getSetCookie();
      if (cookies.length) outputHeaders['set-cookie'] = cookies;
      delete outputHeaders['content-encoding'];
      delete outputHeaders['content-length'];
      delete outputHeaders['transfer-encoding'];
      if (outputHeaders.location && outputHeaders.location.startsWith(upstream.origin)) outputHeaders.location = outputHeaders.location.slice(upstream.origin.length) || '/';
      let output;
      if (sample) {
        const original = await result.json();
        output = JSON.stringify({...original, results: {...original.results, ...sample.results}});
      } else if (url.pathname.startsWith('/api/dashboards/uid/mobile-') && result.ok) {
        const dashboard = await result.json();
        dashboard.dashboard.title += ' (Sample preview)';
        output = JSON.stringify(dashboard);
      } else output = Buffer.from(await result.arrayBuffer());
      response.writeHead(result.status, outputHeaders);
      response.end(output);
    } catch (error) {
      response.writeHead(502, {'Content-Type': 'text/plain'});
      response.end('Local sample preview unavailable: ' + error.message);
    }
  });
  server.listen(Number(process.env.MONITORING_PREVIEW_PORT || 0), '127.0.0.1', () => {
    console.log(`Sample preview: http://127.0.0.1:${server.address().port}/d/mobile-server`);
    console.log('Synthetic quick resources, alerts, filesystems and container health; upstream production settings are unchanged.');
  });
}
