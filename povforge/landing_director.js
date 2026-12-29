// Isolated offline HLAE session for grenade effects. Only numeric views prepared
// from this demo are used. Player POVs use the original director and cache key.
{
    const job = __POVFORGE_JOB__;
    const name = 'povforge-landing';
    let state = 'boot', frame = 0, changed = 0, index = 0, attempts = 0;
    let pose = null, lastView = -1, painted = 0, previous = -1;
    const log = message => mirv.message('[povforge] ' + message + '\n');
    const enter = next => { state = next; changed = frame; };
    function clock() {
        const t = mirv.getDemoTime();
        return typeof t === 'number' && Number.isFinite(t) ? t * job.tickrate : mirv.getDemoTick();
    }
    function end(c, why, at = clock()) {
        mirv.exec('mirv_streams record end');
        log('END ' + c.id + ' tick=' + at.toFixed(3) + ' why=' + why);
        pose = null;
    }
    function fail(why) {
        if (state === 'record') end(job.clips[index], 'camera_error');
        log('ERROR landing ' + why);
        pose = null;
        enter('finish');
    }
    function cut(c, tick) {
        if (tick < previous || tick - previous > Math.max(4, job.tickrate / 3))
            return fail('clock discontinuity at ' + tick);
        if (frame - lastView > 3) return fail('lost view callback');
        // A lost demo clock can keep delivering view callbacks without
        // reporting a pause. Repeated ticks at high capture FPS are normal.
        if (tick > previous) changed = frame;
        if (frame - changed > job.seekRetryFrames || tick > c.end + job.tickrate)
            return fail('recording clock stalled');
        previous = tick;
        const at = clock();
        if (at >= c.end) {
            end(c, 'end_tick', at);
            index++;
            attempts = 0;
            enter(index < job.clips.length ? 'seek' : 'finish');
        } else if (mirv.isDemoPaused()) {
            fail('demo stopped before effect ended');
        }
    }
    function step() {
        frame++;
        const age = frame - changed;
        const c = job.clips[index];
        if (state === 'boot') {
            if (age < job.bootFrames) return;
            if (!mirv.events.cViewRenderSetupView || !job.clips.length ||
                job.clips.some(s => s.cam !== 'landing' || !s.view)) return fail('view override unavailable');
            mirv.events.cViewRenderSetupView.on(name, () => {
                if (!pose || (state !== 'prepare' && state !== 'record')) return;
                painted++;
                lastView = frame;
                return pose;
            });
            for (const cmd of job.setup) mirv.exec(cmd);
            mirv.exec('playdemo "' + job.demo + '"');
            enter('loading');
            return;
        }
        if (state === 'finish') {
            if (age >= job.finishFrames) {
                log('ALL DONE');
                enter('done');
                if (job.quitWhenDone) mirv.exec('quit');
            }
            return;
        }
        if (state === 'done') return;
        const playing = mirv.isPlayingDemo();
        const tick = playing ? mirv.getDemoTick() : -1;
        if (state === 'loading') {
            if (playing && tick > 0) enter('seek');
            else if (age > job.loadTimeoutFrames) fail('demo did not start');
            return;
        }
        if (!playing || !Number.isFinite(tick)) return fail('lost demo');
        if (state === 'record') return cut(c, tick);
        if (state === 'seek') {
            if (!attempts || age > job.seekRetryFrames) {
                if (++attempts > 3) return fail('could not reach ' + c.id);
                const goal = Math.max(1, c.start - job.prerollTicks);
                mirv.exec('demo_gototick ' + goal);
                log('landing seek ' + c.id + ' at ' + goal);
                changed = frame;
                return;
            }
            if (mirv.isDemoPaused()) mirv.exec('demo_resume');
            // A demo can open at tick one with no pre-roll before the first camera.
            if (tick >= c.start - job.prerollTicks - job.tickrate &&
                (tick < c.start || (c.start <= 4 && tick < c.end))) {
                // Roaming avoids the observed player's eyes, hands and flash overlay.
                mirv.exec('spec_mode 4');
                mirv.exec('cl_drawhud_force_radar -1');
                mirv.exec('cl_drawhud 0');
                mirv.exec('r_drawviewmodel 0');
                mirv.exec('spec_show_xray 0');
                mirv.exec('r_spectator_flashbang_opacity 0');
                pose = c.view;
                painted = 0;
                lastView = -1;
                enter('prepare');
            }
            return;
        }
        if (state === 'prepare') {
            if (mirv.isDemoPaused()) mirv.exec('demo_resume');
            if (tick < c.start || (c.start <= 4 && painted < 2 && tick < c.end)) {
                if (age > job.loadTimeoutFrames) fail('preroll stalled');
                return;
            }
            if (tick >= c.end || painted < 2 || frame - lastView > 3)
                return fail('no confirmed pre-effect camera for ' + c.id);
            mirv.exec('mirv_streams record name "' + job.outDir + '/' + c.id + '"');
            mirv.exec('mirv_streams record start');
            log('START ' + c.id + ' tick=' + clock().toFixed(3));
            previous = tick;
            enter('record');
        }
    }
    mirv.events.clientFrameStageNotify.on(name, e => {
        if (e.isBefore || e.curStage !== job.frameStage) return;
        try { step(); } catch (error) { fail(error); }
    });
    log('landing director ready (' + job.clips.length + ' views)');
}
