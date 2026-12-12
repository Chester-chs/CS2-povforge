// CS2 POVForge director, run inside CS2 by HLAE's mirv_script_load.
//
// It drives the whole recording session on its own, frame by frame:
//   load the demo -> for each clip: jump close to it, lock the camera on the
//   followed player, record from the start tick to the end tick -> quit.
//
// Each clip records the selected player in first person. Extra clips can
// select a real kill victim: 3 s before their death and about 1 s after it.
//
// The Python side fills in the JOB constant below with the job as
// JSON before loading this file. Everything it logs starts with "[povforge]"
// so the launcher can read results back from CS2's console.log.
//
// API reference: HLAE mirv-script types (misc/mirv-script/src/types in
// https://github.com/advancedfx/advancedfx).
{
	const JOB = __POVFORGE_JOB__;
	const NAME = 'povforge-director';

	const S = { BOOT: 'boot', LOADING: 'loading', SEEK: 'seek', PREROLL: 'preroll', REC: 'rec', FINISH: 'finish', DONE: 'done' };

	let state = S.BOOT;
	let frame = 0;          // counts processed frames
	let stateFrame = 0;     // frame when the current state started
	let clip = 0;           // index into JOB.clips
	let seekTries = 0;
	let controllerIndex = null;
	let observedOk = false;
	let warmSpeed = 0, previousWarmTick = -1;
	let firstSkinRefresh = false, finalSkinRefresh = false;
	const refreshedPickups = new Set();
	let verifiedEnd = null;
	let roundIndex = 0, previousTick = -1, pausedFrames = 0;

	function log(msg) {
		mirv.message('[povforge] ' + msg + '\n');
	}

	function setState(s) {
		state = s;
		stateFrame = frame;
	}

	function tickNow() {
		const t = mirv.getDemoTick();
		return typeof t === 'number' ? t : -1;
	}

	function exactTick() {
		const time = mirv.getDemoTime();
		return typeof time === 'number' ? time * JOB.tickrate : tickNow();
	}

	function clipSteamid(c) {
		return (c && c.steamid) || JOB.steamid;
	}

	function camOf(c) {
		return (c && c.cam) || 'pov';
	}

	function findController(steamid) {
		const highest = Math.min(mirv.getHighestEntityIndex(), 128);
		for (let i = 1; i <= highest; i++) {
			const e = mirv.getEntityFromIndex(i);
			if (e !== null && e.isPlayerController() && e.getSteamId().toString() === steamid) {
				return i;
			}
		}
		return null;
	}

	// Which controller the demo camera is following right now (or null).
	function observedController() {
		try {
			const local = mirv.getEntityFromSplitScreenPlayer(0);
			if (local === null) return null;
			const pawn = mirv.getEntityFromIndex(mirv.getHandleEntryIndex(local.getPlayerPawnHandle()));
			if (pawn === null) return null;
			const target = mirv.getEntityFromIndex(mirv.getHandleEntryIndex(pawn.getObserverTargetHandle()));
			if (target === null) return null;
			return mirv.getHandleEntryIndex(target.getPlayerControllerHandle());
		} catch (err) {
			return null;
		}
	}

	function localObserverMode() {
		try {
			const local = mirv.getEntityFromSplitScreenPlayer(0);
			if (local === null) return null;
			const pawn = mirv.getEntityFromIndex(mirv.getHandleEntryIndex(local.getPlayerPawnHandle()));
			return pawn === null ? null : pawn.getObserverMode();
		} catch (err) {
			return null;
		}
	}

	function lockCamera(c) {
		if (controllerIndex === null) {
			controllerIndex = findController(clipSteamid(c));
			if (controllerIndex === null) return;
		}
		const cam = camOf(c);
		if (observedController() !== controllerIndex) {
			mirv.exec('spec_player ' + controllerIndex);
			mirv.exec('spec_mode 2');
		} else if (!observedOk) {
			// A demo can already follow this player in chase mode. Older HLAE
			// builds may not expose getObserverMode, so request first person here too.
			mirv.exec('spec_mode 2');
			observedOk = true;
			log('camera locked on ' + (c && c.player ? c.player : JOB.player) + ' (entity ' + controllerIndex + ', ' + cam + ')');
		}
		const want = 2;
		const mode = localObserverMode();
		if (mode !== null && mode !== want) mirv.exec('spec_mode ' + want);
	}

	function failCamera(c, err) {
		log('ERROR camera ' + err);
		if (state === S.REC) stopRecording(c, 'camera_error');
		setState(S.FINISH);
	}

	function currentPlayer(c) {
		if (controllerIndex === null) return false;
		const e = mirv.getEntityFromIndex(controllerIndex);
		return e !== null && e.isPlayerController() && e.getSteamId().toString() === clipSteamid(c);
	}

	function onTarget(c) {
		const mode = localObserverMode();
		return currentPlayer(c) && observedController() === controllerIndex && (mode === null || mode === 2);
	}

	// The native observer owns the picture from death until the next spawn.
	// No seek, stop or spec command is allowed in that interval.
	function followMatch(c, tick) {
		if (tick < previousTick || tick - previousTick > Math.max(c.startTolerance, JOB.tickrate / 4)) {
			failCamera(c, 'match clock jumped at ' + tick);
			return;
		}
		previousTick = tick;
		while (roundIndex + 1 < c.rounds.length && tick >= c.rounds[roundIndex + 1].start_tick) {
			roundIndex++;
			controllerIndex = null;
			observedOk = false;
		}
		const r = c.rounds[roundIndex];
		if (typeof r.death_tick === 'number' && tick >= r.death_tick) return;
		// A final result screen can have no observable pawn. An identifiable
		// different player while the selected one is alive is still a failure.
		if (roundIndex === c.rounds.length - 1 && tick >= r.end_tick && observedController() === null) return;
		if (onTarget(c)) return;
		// CS2 can reassign an entity slot at halftime. Only allow a brief
		// re-acquisition during the buy, never a missed live POV.
		if (tick <= r.start_tick + JOB.tickrate / 2 && tick <= r.freeze_end_tick) {
			controllerIndex = null;
			observedOk = false;
			lockCamera(c);
			if (onTarget(c) || tick < r.freeze_end_tick) return;
		}
		failCamera(c, 'lost player in round ' + r.round_number + ' at ' + tick);
	}

	function seekTo(c) {
		const target = Math.max(1, c.start - JOB.prerollTicks);
		mirv.exec('demo_gototick ' + target);
		seekTries++;
		log('seek clip ' + c.id + ' to tick ' + target + ' (try ' + seekTries + ')');
	}

	// Jumping directly to a clutch can skip the creation of a dropped weapon's
	// materials. Let CS2 create the actual demo inventory in chronological order.
	function warmMaterials(c, tick) {
		const warm = JOB.linearWarmup, hz = JOB.tickrate;
		if (mirv.isDemoPaused()) mirv.exec('demo_resume');
		if (previousWarmTick > tick + 2 * hz) {
			controllerIndex = null;
			observedOk = false;
			log('reacquiring observer after demo baseline reset at ' + tick);
			for (const t of refreshedPickups) if (t >= tick) refreshedPickups.delete(t);
		}
		previousWarmTick = tick;
		const finalAt = warm.refreshTick;
		const near = tick >= c.start - 8 * hz || (typeof finalAt === 'number' && tick >= finalAt - 2 * hz);
		const buying = warm.pickups.some(t => tick >= t - 5 * hz && tick < t + 5 * hz);
		const speed = near || buying ? 1 : warm.speed;
		if (speed !== warmSpeed) {
			mirv.exec('demo_timescale ' + speed);
			warmSpeed = speed;
			log('material warmup ' + speed + 'x at ' + tick);
		}
		if (near || buying || frame % 12 === 0) {
			const target = findController(clipSteamid(c));
			if (target !== controllerIndex || observedController() !== target) observedOk = false;
			controllerIndex = target;
			if (target !== null) lockCamera(c);
		}
		if (controllerIndex !== null && observedController() === controllerIndex) {
			let refresh = !firstSkinRefresh;
			firstSkinRefresh = true;
			for (const t of warm.pickups) {
				if (!refreshedPickups.has(t) && tick >= t + hz && tick < t + 5 * hz) {
					refreshedPickups.add(t);
					refresh = true;
				}
			}
			if (!finalSkinRefresh && typeof finalAt === 'number' && tick >= finalAt && tick < finalAt + hz) {
				finalSkinRefresh = true;
				refresh = true;
			}
			if (refresh) {
				mirv.exec('regenerate_weapon_skins');
				log('refreshed observed weapon materials at ' + tick);
			}
		}
		if (tick >= c.start - hz) {
			if (tick > c.start + 0.4 * hz) { failCamera(c, 'material warmup overshot'); return; }
			setState(S.PREROLL);
		}
	}

	function startRecording(c) {
		verifiedEnd = null;
		roundIndex = pausedFrames = 0;
		previousTick = tickNow();
		// Apply the capture HUD after the seek and observer change, once per take.
		for (const cmd of JOB.captureHud) mirv.exec(cmd);
		mirv.exec('mirv_streams record name "' + JOB.outDir + '/' + c.id + '"');
		mirv.exec('mirv_streams record start');
		log('START ' + c.id + ' tick=' + exactTick().toFixed(3));
	}

	function stopRecording(c, why, at = exactTick()) {
		mirv.exec('mirv_streams record end');
		log('END ' + c.id + ' tick=' + at.toFixed(3) + ' why=' + why);
	}

	function nextClip() {
		clip++;
		seekTries = 0;
		observedOk = false;
		if (clip >= JOB.clips.length) {
			setState(S.FINISH);
		} else {
			setState(S.SEEK);
		}
	}

	function step() {
		frame++;
		const playing = mirv.isPlayingDemo();
		const tick = playing ? tickNow() : -1;
		const c = clip < JOB.clips.length ? JOB.clips[clip] : null;

		switch (state) {
			case S.BOOT:
				// Give the main menu a moment, then set up and load the demo.
				if (frame - stateFrame < JOB.bootFrames) return;
				if (JOB.clips.some(c => camOf(c) !== 'pov')) {
					log('ERROR only first-person clips are supported');
					setState(S.FINISH);
					return;
				}
				for (const cmd of JOB.setup) mirv.exec(cmd);
				mirv.exec('playdemo "' + JOB.demo + '"');
				log('loading ' + JOB.demo);
				setState(S.LOADING);
				return;

			case S.LOADING:
				if (playing && tick > 0) {
					log('demo playing at tick ' + tick + ', ' + JOB.clips.length + ' clips to record');
					if (c && c.rounds && c.start <= JOB.prerollTicks + 1) {
						setState(S.PREROLL); // no warmup available before this recording
					} else {
						setState(JOB.clips.length ? S.SEEK : S.FINISH);
					}
				} else if (frame - stateFrame > JOB.loadTimeoutFrames) {
					log('ERROR demo did not start');
					setState(S.FINISH);
				}
				return;

			case S.SEEK: {
				if (!playing) { log('ERROR demo stopped while seeking'); setState(S.FINISH); return; }
				if (JOB.linearWarmup) { warmMaterials(c, tick); return; }
				const waited = frame - stateFrame;
				if (seekTries === 0 || waited > JOB.seekRetryFrames) {
					if (seekTries < 3) {
						seekTo(c);
						stateFrame = frame;
						return;
					}
					if (tick >= c.start && tick < c.end) {
						// Couldn't land before the clip: record what's left of it.
						log('WARNING clip ' + c.id + ' starts late at tick ' + tick);
						controllerIndex = null;
						setState(S.PREROLL);  // still require the requested player before recording
					} else {
						log('ERROR could not reach clip ' + c.id + ', skipping it');
						nextClip();
					}
					return;
				}
				if (mirv.isDemoPaused()) mirv.exec('demo_resume');
				// Arrived shortly before the clip start: wait there for it.
				if (tick >= c.start - JOB.prerollTicks - JOB.tickrate && tick < c.start) {
					controllerIndex = null;  // entity indices can change across a seek
					setState(S.PREROLL);
				}
				return;
			}

			case S.PREROLL:
				if (mirv.isDemoPaused()) mirv.exec('demo_resume');
				if (c.rounds) {
					if (tick > c.start + c.startTolerance) {
						failCamera(c, 'missed first round start');
						return;
					}
					if (!currentPlayer(c)) controllerIndex = null;
				}
				lockCamera(c);
				if (tick >= c.end) {
					log('ERROR could not lock camera for clip ' + c.id + ', skipping it');
					nextClip();
				} else if (tick >= c.start && controllerIndex !== null && observedController() === controllerIndex
					&& (!c.rounds || onTarget(c))) {
					startRecording(c);
					setState(S.REC);
				} else if (!playing) {
					log('ERROR demo stopped before clip ' + c.id);
					setState(S.FINISH);
				}
				return;

			case S.REC: {
				// CS2 can pause at the final demo tick. It is a complete take
				// only when we reached the requested boundary with a valid POV.
				const reachedEnd = playing && tick >= c.end;
				if (c.rounds && playing) {
					if (!reachedEnd && mirv.isDemoPaused()) {
						// A paused *player* differs from a recorded match timeout:
						// never seek through either one. A stuck demo is incomplete.
						if (++pausedFrames > 5) { failCamera(c, 'match stalled before its end'); return; }
						mirv.exec('demo_resume');
					} else pausedFrames = 0;
					followMatch(c, tick);
					if (state === S.REC && reachedEnd) {
						stopRecording(c, 'end_tick');
						nextClip();
					}
					return;
				}
				if (!playing || (mirv.isDemoPaused() && !reachedEnd)) {
					if (!playing && verifiedEnd !== null) stopRecording(c, 'end_tick', verifiedEnd);
					else stopRecording(c, 'demo_end');
					nextClip();
					return;
				}
				// Victim replays run past the death: from then on CS2's own death view
				// plays untouched (no spec commands), and leaving the victim ends the take.
				const nativeResult = typeof c.resultFrom === 'number' && tick >= c.resultFrom;
				const afterDeath = typeof c.death === 'number' && tick >= c.death;
				if (!nativeResult && (controllerIndex === null || observedController() !== controllerIndex)) {
					if (afterDeath) {
						stopRecording(c, 'after_death');
						nextClip();
					} else if (verifiedEnd !== null) {
						// The POV switched during the capture-only tail. Its
						// requested interval had already finished on target.
						stopRecording(c, 'end_tick');
						nextClip();
					} else {
						failCamera(c, 'target player changed during recording');
					}
					return;
				}
				if (reachedEnd) {
					verifiedEnd = exactTick();
					const tail = JOB.linearWarmup ? (JOB.linearWarmup.tailTicks || 0) : 0;
					if (tick >= c.end + tail || mirv.isDemoPaused()) {
						stopRecording(c, 'end_tick', verifiedEnd);
						nextClip();
					}
				} else if (!nativeResult && !afterDeath) {
					lockCamera(c);
				}
				return;
			}

			case S.FINISH:
				// Let the encoder finish writing, then close the game.
				if (frame - stateFrame >= JOB.finishFrames) {
					log('ALL DONE');
					setState(S.DONE);
					if (JOB.quitWhenDone) mirv.exec('quit');
				}
				return;

			default:
				return;
		}
	}

	// Run once per rendered frame. The render-pass stage number comes from
	// HLAE's docs; if a game update changes it, fall back to the stage that
	// fires most often so the director still runs.
	let activeStage = JOB.frameStage;
	let events = 0;
	const stageCounts = {};
	mirv.events.clientFrameStageNotify.on(NAME, (e) => {
		if (e.isBefore) return;
		events++;
		if (frame === 0 && e.curStage !== activeStage) {
			stageCounts[e.curStage] = (stageCounts[e.curStage] || 0) + 1;
			if (events === 2000) {
				let best = activeStage, n = -1;
				for (const k in stageCounts) if (stageCounts[k] > n) { n = stageCounts[k]; best = Number(k); }
				log('WARNING frame stage ' + activeStage + ' never seen, using ' + best);
				activeStage = best;
			}
		}
		if (e.curStage !== activeStage) return;
		try {
			step();
		} catch (err) {
			log('ERROR ' + err);
			const c = clip < JOB.clips.length ? JOB.clips[clip] : null;
			if (c && state === S.REC) stopRecording(c, 'error');
			setState(S.FINISH);
		}
	});

	log('director loaded for ' + JOB.player + ' (' + JOB.clips.length + ' clips)');
}
