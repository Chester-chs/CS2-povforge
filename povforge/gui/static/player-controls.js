// Enhance the existing video element so review cuts, trial playback and event jumps
// continue to work with its normal media events and currentTime.
(() => {
  const words = {
    controls: ['播放控件', 'Playback controls'], play: ['播放', 'Play'], pause: ['暂停', 'Pause'],
    seek: ['播放进度', 'Playback position'], mute: ['静音', 'Mute'], unmute: ['取消静音', 'Unmute'],
    volume: ['音量', 'Volume'], fullscreen: ['全屏', 'Full screen'], exit: ['退出全屏', 'Exit full screen'],
    options: ['播放选项', 'Playback options'], speed: ['播放速度', 'Playback speed'],
    pip: ['画中画', 'Picture in picture']
  };
  const clamp = (value, max) => Math.max(0, Math.min(max, value));
  function clock(seconds) {
    const total = Math.floor(Number.isFinite(seconds) ? seconds : 0);
    const pad = value => String(value).padStart(2, '0');
    const minutes = Math.floor(total / 60);
    return (minutes >= 60 ? Math.floor(minutes / 60) + ':' + pad(minutes % 60) : minutes) + ':' + pad(total % 60);
  }

  class PovPlayer extends HTMLElement {
    connectedCallback() {
      const template = document.getElementById('media-transport-template');
      const video = this.querySelector('video');
      if (!video || !template || this.events) return;
      this.video = video;
      this.append(template.content.cloneNode(true));
      this.bar = this.querySelector('.media-transport');
      this.menu = this.querySelector('.media-menu');
      this.seek = this.querySelector('.media-seek');
      this.volume = this.querySelector('.media-volume');
      this.current = this.querySelector('.media-current');
      this.duration = this.querySelector('.media-duration');
      this.options = this.querySelector('.media-options');
      this.lastVolume = video.volume || 1;
      this.scrubbing = false;
      this.pendingSeek = null;
      this.events = new AbortController();
      const listen = (node, event, fn) => node.addEventListener(event, fn, {signal: this.events.signal});
      listen(this.querySelector('.media-play'), 'click', () => this.togglePlay());
      listen(this.querySelector('.media-mute'), 'click', () => this.toggleMute());
      listen(this.querySelector('.media-fullscreen'), 'click', () => this.toggleFullscreen());
      listen(this.options, 'click', () => this.setMenu(this.menu.hidden));
      listen(this.querySelector('.media-speed'), 'change', event => {
        video.playbackRate = Number(event.target.value);
        this.setMenu(false, true);
      });
      const pip = this.querySelector('.media-pip');
      pip.hidden = !document.pictureInPictureEnabled || !video.requestPictureInPicture || video.disablePictureInPicture;
      listen(pip, 'click', () => {
        const action = document.pictureInPictureElement === video
          ? document.exitPictureInPicture() : video.requestPictureInPicture();
        action.catch(() => {});
        this.setMenu(false, true);
      });
      listen(document, 'pointerdown', event => {
        if (!this.menu.hidden && !this.menu.contains(event.target) && !this.options.contains(event.target)) this.setMenu(false);
      });
      listen(this, 'focusout', event => {
        if (!this.contains(event.relatedTarget)) this.setMenu(false);
      });
      listen(document, 'fullscreenchange', () => this.syncState());
      listen(this.volume, 'input', () => this.setVolume(this.volume.valueAsNumber));
      listen(this.seek, 'input', () => {
        this.scrubbing = true;
        this.pendingSeek = this.seek.valueAsNumber;
        this.showTime(this.pendingSeek);
        this.scheduleSeek();
      });
      const finishSeek = () => {
        if (!this.scrubbing) return;
        cancelAnimationFrame(this.seekFrame);
        this.seekFrame = 0;
        this.scrubbing = false;
        this.pendingSeek = null;
        this.seekTo(this.seek.valueAsNumber);
      };
      listen(this.seek, 'change', finishSeek);
      listen(this.seek, 'pointercancel', finishSeek);
      listen(this.seek, 'blur', finishSeek);
      for (const event of ['play', 'pause', 'ended', 'volumechange', 'ratechange', 'loadedmetadata', 'durationchange', 'error']) {
        listen(video, event, () => this.syncState());
      }
      listen(video, 'emptied', () => {
        this.scrubbing = false;
        this.pendingSeek = null;
        this.setMenu(false);
        this.syncState();
      });
      listen(video, 'timeupdate', () => {
        if (!this.scrubbing) this.showTime(video.currentTime);
      });
      listen(video, 'seeked', () => this.scheduleSeek());
      listen(video, 'click', () => {
        video.focus({preventScroll: true});
        this.togglePlay();
      });
      listen(video, 'dblclick', () => this.toggleFullscreen());
      for (const event of ['pointermove', 'pointerdown', 'pointerup', 'focusin']) listen(this, event, () => this.wake());
      listen(this, 'keydown', event => this.key(event));
      this.labels = new MutationObserver(() => this.syncState());
      this.labels.observe(document.documentElement, {attributes: true, attributeFilter: ['lang']});
      video.tabIndex = 0;
      this.syncState();
      video.controls = false;
      this.setAttribute('data-enhanced', '');
    }
    disconnectedCallback() {
      if (!this.events) return;
      this.events.abort();
      this.events = null;
      this.labels.disconnect();
      cancelAnimationFrame(this.seekFrame);
      this.seekFrame = 0;
      clearTimeout(this.sleepTimer);
      this.bar.remove();
      this.menu.remove();
      this.video.controls = true;
      this.removeAttribute('data-enhanced');
    }
    syncState() {
      const v = this.video;
      const muted = v.muted || !v.volume;
      const playing = !v.paused && !v.ended;
      this.toggleAttribute('data-playing', playing);
      this.toggleAttribute('data-muted', muted);
      this.querySelector('.media-play').dataset.label = playing ? 'pause' : 'play';
      this.querySelector('.media-mute').dataset.label = muted ? 'unmute' : 'mute';
      const full = this.querySelector('.media-fullscreen');
      full.dataset.label = document.fullscreenElement === this ? 'exit' : 'fullscreen';
      full.hidden = !document.fullscreenEnabled;
      const lang = document.documentElement.lang.startsWith('zh') ? 0 : 1;
      for (const el of this.querySelectorAll('[data-label]')) {
        const value = words[el.dataset.label][lang];
        el.setAttribute('aria-label', value);
        if (el !== this.bar) el.title = value;
      }
      for (const el of this.menu.querySelectorAll('[data-caption]')) el.textContent = words[el.dataset.caption][lang];
      this.querySelector('.media-speed').value = String(v.playbackRate);
      this.seek.disabled = !Number.isFinite(v.duration) || v.duration <= 0;
      this.seek.max = this.seek.disabled ? 0 : v.duration;
      this.duration.textContent = clock(v.duration);
      this.volume.value = muted ? 0 : v.volume;
      this.volume.style.setProperty('--range-progress', (100 * this.volume.valueAsNumber) + '%');
      if (v.volume > 0) this.lastVolume = v.volume;
      if (!this.scrubbing) this.showTime(v.currentTime);
      this.wake();
    }
    showTime(value) {
      this.seek.value = value;
      const fraction = this.video.duration > 0 ? value / this.video.duration : 0;
      this.seek.style.setProperty('--range-progress', clamp(fraction * 100, 100) + '%');
      const time = clock(value);
      if (this.current.textContent !== time) this.current.textContent = time;
      this.seek.setAttribute('aria-valuetext', time + ' / ' + this.duration.textContent);
    }
    // Keep at most one intermediate media seek in flight; always apply the final
    // release position, even if the decoder is still working on an earlier frame.
    scheduleSeek() {
      if (this.pendingSeek === null || this.seekFrame || this.video.seeking) return;
      this.seekFrame = requestAnimationFrame(() => {
        this.seekFrame = 0;
        if (this.pendingSeek !== null) this.seekTo(this.pendingSeek);
        this.pendingSeek = null;
      });
    }
    seekTo(time) {
      if (!this.seek.disabled && Number.isFinite(time)) {
        this.video.currentTime = clamp(time, this.video.duration);
        this.showTime(this.video.currentTime);
      }
    }
    togglePlay() {
      const v = this.video;
      if (v.paused || v.ended) v.play().catch(() => {});
      else v.pause();
    }
    setVolume(amount) {
      this.video.volume = clamp(amount, 1);
      this.video.muted = !this.video.volume;
    }
    toggleMute() {
      if (!this.video.volume) this.setVolume(this.lastVolume);
      else this.video.muted = !this.video.muted;
    }
    toggleFullscreen() {
      if (!document.fullscreenEnabled) return;
      const action = document.fullscreenElement === this ? document.exitFullscreen() : this.requestFullscreen();
      action.catch(() => {});
    }
    setMenu(open, focusButton = false) {
      this.menu.hidden = !open;
      this.options.setAttribute('aria-expanded', String(open));
      if (open) this.menu.querySelector('select').focus();
      else if (focusButton) this.options.focus();
    }
    wake() {
      this.removeAttribute('data-idle');
      clearTimeout(this.sleepTimer);
      if (!this.video.paused) this.sleepTimer = setTimeout(() => this.setAttribute('data-idle', ''), 2600);
    }
    key(event) {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === 'escape' && !this.menu.hidden) {
        event.preventDefault();
        this.setMenu(false, true);
        return;
      }
      if (event.target.closest('.media-menu')) return;
      if (event.target.closest('button') && (key === ' ' || key === 'enter')) return;
      if (event.target === this.volume && ['arrowleft', 'arrowright', 'arrowup', 'arrowdown', 'home', 'end'].includes(key)) return;
      const v = this.video;
      switch (key) {
        case ' ': case 'k': if (!event.repeat) this.togglePlay(); break;
        case 'arrowleft': this.seekTo(v.currentTime - 5); break;
        case 'arrowright': this.seekTo(v.currentTime + 5); break;
        case 'home': this.seekTo(0); break;
        case 'end': this.seekTo(v.duration); break;
        case 'arrowup': this.setVolume((v.muted ? 0 : v.volume) + .05); break;
        case 'arrowdown': this.setVolume((v.muted ? 0 : v.volume) - .05); break;
        case 'm': if (!event.repeat) this.toggleMute(); break;
        case 'f': if (!event.repeat) this.toggleFullscreen(); break;
        default: return;
      }
      event.preventDefault();
      this.wake();
    }
  }
  customElements.define('pov-player', PovPlayer);
})();
