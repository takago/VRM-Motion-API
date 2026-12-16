/** One active request and at most one prepared clip per session. */
export class ContinuousDemo {
  constructor(callbacks) {
    this.callbacks = callbacks;
    this.session = null;
    // Serialize requests across stop/restart as well as within one session.
    this.inflight = null;
  }
  start(index) {
    if (this.session) return;
    const controller = new AbortController();
    this.session = { controller, signal: controller.signal, current: null,
      next: index, fetching: null, ready: null, ended: false };
    this.prepare(this.session);
  }
  select(index) {
    const s = this.session;
    if (!s || index === s.current || index === s.next) return;
    s.next = index;
    s.ready = null;
    this.callbacks.changed();
    this.prepare(s);
  }
  stop(error) {
    const s = this.session;
    if (!s) return;
    this.session = null;
    s.controller.abort();
    s.ready = null;
    this.callbacks.stopped(error);
  }
  ended() {
    const s = this.session;
    if (!s) return;
    s.ended = true;
    this.callbacks.changed();
    this.advance(s);
  }
  async prepare(s) {
    if (this.session !== s || this.inflight || s.ready) return;
    const index = s.next;
    this.inflight = s;
    s.fetching = index;
    try {
      this.callbacks.changed();
      const file = await this.callbacks.generate(index, s.signal);
      if (this.session !== s || s.next !== index) return;
      const anim = await this.callbacks.decode(file);
      if (this.session !== s || s.next !== index) return;
      s.ready = {file, anim};
      this.callbacks.prepared(index);
    } catch (error) {
      if (this.session === s) this.stop(error);
    } finally {
      s.fetching = null;
      this.inflight = null;
      const current = this.session;
      if (current) {
        this.callbacks.changed();
        if (current.ready) {
          if (current.current === null || current.ended) this.advance(current);
        } else this.prepare(current);
      }
    }
  }
  advance(s) {
    if (this.session !== s || !s.ready) return;
    const {file, anim} = s.ready;
    try {
      this.callbacks.present(file, anim);
      s.current = s.next;
      s.next = this.callbacks.chooseNext(s.current);
      s.ready = null;
      s.ended = false;
      this.callbacks.changed();
      this.prepare(s);
    } catch (error) {
      this.stop(error);
    }
  }
}
