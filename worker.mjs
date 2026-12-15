import { DurableObject } from 'cloudflare:workers';

export class SolarisContainer extends DurableObject {
  starting;
  async ready() {
    const container = this.ctx.container;
    if (!container.running) container.start({enableInternet: true});
    await container.setInactivityTimeout(120000);
    const port = container.getTcpPort(8501);
    let lastError;
    for (let attempt = 0; attempt < 120; attempt++) {
      try {
        const response = await port.fetch('http://container/_stcore/health', {signal: AbortSignal.timeout(1000)});
        const ok = response.ok;
        await response.body?.cancel();
        if (ok) return;
      } catch (error) { lastError = error; }
      await scheduler.wait(500);
    }
    throw new Error('SOLARIS container is not ready', {cause: lastError});
  }
  async fetch(request) {
    this.starting ??= this.ready().finally(() => { this.starting = undefined; });
    await this.starting;
    const url = new URL(request.url);
    url.protocol = 'http:';
    url.host = 'container';
    const forwarded = new Request(url, request);
    forwarded.headers.delete('host');
    return this.ctx.container.getTcpPort(8501).fetch(forwarded);
  }
}

export default {
  fetch(request, env) {
    return env.SOLARIS.getByName('solaris').fetch(request);
  }
};
