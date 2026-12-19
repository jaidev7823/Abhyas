<script lang="ts">
	import { onMount, tick } from 'svelte';
	import type { ReferenceData, Word } from '$lib/types';

	interface Props {
		reference: ReferenceData;
		comparisonReference?: ReferenceData | null;
		currentTime: number;
		isPlaying: boolean;
		followMode?: 'scroll' | 'snap' | 'none';
		onSeek: (t: number) => void;
		onPlay?: () => void;
		onPause?: () => void;
	}

	let {
		reference,
		comparisonReference = null,
		currentTime,
		isPlaying,
		followMode = 'scroll',
		onSeek,
		onPlay = () => {},
		onPause = () => {},
	}: Props = $props();

	// --- Curve Visibility State ---
	let showMasterVol = $state(true);
	let showAttemptVol = $state(true);
	let showMasterPitch = $state(true);
	let showAttemptPitch = $state(true);

	// --- Layout, Zoom & Follow State ---
	const BASE_PX_PER_SEC = 140;
	const MAX_PX_PER_SEC = 600;
	const PAD_LEFT = 16;
	const PAD_RIGHT = 24;
	const WORD_GAP = 6;

	let containerEl = $state<HTMLDivElement | null>(null);
	let scrollerEl = $state<HTMLDivElement | null>(null);
	let containerWidth = $state(800);
	let userPxPerSec = $state(BASE_PX_PER_SEC);
	let followPlayhead = $state(true);

	let lastAutoScrollLeft = 0;
	let suppressScrollEventUntil = 0;
	let wasPlaying = false;
	let lastRefRef: ReferenceData | null = null;

	// --- Derived Responsive Metrics ---
	let isCompact = $derived(containerWidth < 560);
	let yAxisWidth = $derived(isCompact ? 42 : 52);
	let viewportWidth = $derived(Math.max(180, containerWidth - yAxisWidth));

	let duration = $derived(Math.max(0.1, reference.duration, comparisonReference?.duration ?? 0));
	let fitPxPerSec = $derived(Math.max(20, (viewportWidth - PAD_LEFT - PAD_RIGHT) / duration));
	let minPxPerSec = $derived(Math.min(fitPxPerSec, 24));
	let pxPerSec = $derived(Math.max(minPxPerSec, Math.min(MAX_PX_PER_SEC, userPxPerSec)));
	let zoomPercent = $derived(Math.round((pxPerSec / BASE_PX_PER_SEC) * 100));

	let contentWidth = $derived(Math.max(viewportWidth, PAD_LEFT + duration * pxPerSec + PAD_RIGHT));
	const timeToX = (t: number) => PAD_LEFT + Math.max(0, Math.min(duration, t)) * pxPerSec;
	let cursorX = $derived(timeToX(currentTime));
	let pillX = $derived(Math.max(2, Math.min(contentWidth - 46, cursorX - 22)));

	// --- Multi-Lane Non-Overlapping Word Packing ---
	interface PlacedWord {
		word: Word;
		index: number;
		lane: number;
		tagStartX: number;
		tagW: number;
		anchorX: number;
		tagY: number;
		tagHeight: number;
	}

	let tagHeight = $derived(isCompact ? 17 : 19);
	let laneStep = $derived(tagHeight + 5);

	let packedWords = $derived.by(() => {
		const raw = (reference.words ?? []).map((word, index) => {
			const anchorX = timeToX(word.end);
			const tagW = Math.max(32, word.word.length * (isCompact ? 6.6 : 7.4) + 14);
			const tagStartX = Math.max(4, Math.min(contentWidth - tagW - 4, anchorX - tagW));
			return { word, index, anchorX, tagW, tagStartX, tagEndX: tagStartX + tagW };
		});

		// Sort left-to-right for tight greedy lane packing (no horizontal overlap)
		raw.sort((a, b) => a.tagStartX - b.tagStartX || a.anchorX - b.anchorX);

		const laneRightEdges: number[] = [];
		const placed: PlacedWord[] = [];

		for (const item of raw) {
			let assignedLane = -1;
			for (let l = 0; l < laneRightEdges.length; l++) {
				if (laneRightEdges[l] + WORD_GAP <= item.tagStartX) {
					assignedLane = l;
					break;
				}
			}
			if (assignedLane === -1) {
				assignedLane = laneRightEdges.length;
				laneRightEdges.push(item.tagEndX);
			} else {
				laneRightEdges[assignedLane] = item.tagEndX;
			}
			placed.push({
				word: item.word,
				index: item.index,
				lane: assignedLane,
				tagStartX: item.tagStartX,
				tagW: item.tagW,
				anchorX: item.anchorX,
				tagY: 8 + assignedLane * laneStep,
				tagHeight,
			});
		}

		return {
			items: placed,
			laneCount: Math.max(2, laneRightEdges.length),
		};
	});

	let wordZoneHeight = $derived(12 + packedWords.laneCount * laneStep);
	let pitchTop = $derived(wordZoneHeight + 8);
	let pitchHeight = $derived(isCompact ? 84 : 108);
	let pitchBottom = $derived(pitchTop + pitchHeight);
	let volTop = $derived(pitchBottom + 12);
	let volHeight = $derived(isCompact ? 50 : 60);
	let volBottom = $derived(volTop + volHeight);
	let svgHeight = $derived(volBottom + 22);

	// --- Pitch & RMS bounds ---
	let validPitches = $derived(
		[...reference.pitch, ...(comparisonReference?.pitch ?? [])].filter((p) => p > 10)
	);
	let maxPitch = $derived(Math.max(280, ...validPitches));
	let minPitch = $derived(validPitches.length > 0 ? Math.max(40, Math.min(100, ...validPitches)) : 50);
	let maxRms = $derived(Math.max(0.05, ...reference.rms, ...(comparisonReference?.rms ?? [0.05])));

	// --- Point & Path Generators ---
	function generatePoints(times: number[], values: number[], max: number, top: number, bottom: number, min = 0): string {
		if (!times || times.length === 0) return '';
		return times
			.map((t, i) => {
				const x = timeToX(t);
				const val = values[i] ?? 0;
				const norm = max > min ? Math.min(1, Math.max(0, (val - min) / (max - min))) : 0;
				const y = bottom - norm * (bottom - top);
				return `${x.toFixed(1)},${y.toFixed(1)}`;
			})
			.join(' ');
	}

	function generatePitchPath(times: number[], pitch: number[], min: number, max: number, top: number, bottom: number): string {
		if (!times || times.length === 0) return '';
		let path = '';
		let inVoiced = false;
		for (let i = 0; i < times.length; i++) {
			const p = pitch[i] ?? 0;
			const t = times[i];
			const x = timeToX(t);
			if (p > 10) {
				const norm = max > min ? Math.min(1, Math.max(0, (p - min) / (max - min))) : 0;
				const y = bottom - norm * (bottom - top);
				if (!inVoiced) {
					path += ` M ${x.toFixed(1)} ${y.toFixed(1)}`;
					inVoiced = true;
				} else {
					path += ` L ${x.toFixed(1)} ${y.toFixed(1)}`;
				}
			} else {
				inVoiced = false;
			}
		}
		return path;
	}

	function generateAreaPath(times: number[], values: number[], max: number, top: number, bottom: number, min = 0): string {
		const pts = generatePoints(times, values, max, top, bottom, min);
		if (!pts || times.length === 0) return '';
		const startX = timeToX(times[0]);
		const endX = timeToX(times[times.length - 1]);
		return `M ${startX.toFixed(1)} ${bottom} L ${pts} L ${endX.toFixed(1)} ${bottom} Z`;
	}

	// Master Paths
	let masterPitchPath = $derived(generatePitchPath(reference.times, reference.pitch, minPitch, maxPitch, pitchTop, pitchBottom));
	let masterVolPts = $derived(generatePoints(reference.times, reference.rms, maxRms, volTop, volBottom));
	let masterVolArea = $derived(generateAreaPath(reference.times, reference.rms, maxRms, volTop, volBottom));

	// Attempt Paths
	let attemptPitchPath = $derived(
		comparisonReference
			? generatePitchPath(comparisonReference.times, comparisonReference.pitch, minPitch, maxPitch, pitchTop, pitchBottom)
			: ''
	);
	let attemptVolPts = $derived(
		comparisonReference
			? generatePoints(comparisonReference.times, comparisonReference.rms, maxRms, volTop, volBottom)
			: ''
	);

	// Adaptive time ticks based on pixels per second so labels stay spacious
	let timeStep = $derived.by(() => {
		const minPxBetweenTicks = isCompact ? 58 : 72;
		const idealSec = minPxBetweenTicks / pxPerSec;
		const candidates = [0.2, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60];
		return candidates.find((c) => c >= idealSec) ?? 60;
	});
	let timeTicks = $derived.by(() => {
		const ticks: number[] = [];
		for (let t = 0; t <= duration + 0.0001; t += timeStep) {
			ticks.push(Number(t.toFixed(3)));
		}
		return ticks;
	});

	// --- 3-Phase Auto-Panning (Centered Playhead) ---
	function setProgrammaticScroll(targetLeft: number) {
		if (!scrollerEl) return;
		const maxScroll = Math.max(0, contentWidth - viewportWidth);
		const clamped = Math.max(0, Math.min(maxScroll, targetLeft));
		if (Math.abs(scrollerEl.scrollLeft - clamped) < 0.5) return;
		lastAutoScrollLeft = clamped;
		suppressScrollEventUntil = performance.now() + 80;
		scrollerEl.scrollLeft = clamped;
	}

	function centerOnTime(t: number) {
		const x = timeToX(t);
		setProgrammaticScroll(x - viewportWidth / 2);
	}

	function resumeFollow() {
		followPlayhead = true;
		centerOnTime(currentTime);
	}

	// Reset scroll & auto-follow when switching tracks/sentences
	$effect(() => {
		if (reference !== lastRefRef) {
			lastRefRef = reference;
			followPlayhead = true;
			userPxPerSec = Math.max(BASE_PX_PER_SEC, fitPxPerSec > BASE_PX_PER_SEC ? fitPxPerSec : BASE_PX_PER_SEC);
			tick().then(() => setProgrammaticScroll(0));
		}
	});

	// Re-enable auto-follow when playback starts
	$effect(() => {
		if (followMode !== 'none' && isPlaying && !wasPlaying) {
			followPlayhead = true;
			if (followMode === 'snap') ensurePlayheadVisible(currentTime);
			else centerOnTime(currentTime);
		}
		wasPlaying = isPlaying;
	});

	function ensurePlayheadVisible(t: number) {
		if (!scrollerEl) return;
		const x = timeToX(t);
		const inView = x - scrollerEl.scrollLeft;
		if (inView > viewportWidth * 0.8 || inView < viewportWidth * 0.12) {
			setProgrammaticScroll(x - viewportWidth * 0.15);
		}
	}

	// 3-phase follow during playback/seek when followPlayhead is active
	// Phase 1 (start): cursor moves 0 -> center while scrollLeft stays 0
	// Phase 2 (middle): cursor stays centered while timeline scrolls right-to-left
	// Phase 3 (end): scrollLeft clamps at maxScroll and cursor moves center -> end
	// snap mode: the view stays put and jumps one page whenever the cursor
	// leaves the middle band, so movement happens in chunks instead of every frame.
	$effect(() => {
		const _x = cursorX;
		const _vw = viewportWidth;
		const _cw = contentWidth;
		if (!scrollerEl || !followPlayhead || followMode === 'none') return;
		if (!isPlaying) return;
		if (followMode === 'snap') {
			const inView = _x - scrollerEl.scrollLeft;
			if (inView > _vw * 0.8) {
				setProgrammaticScroll(_x - _vw * 0.15);
			} else if (inView < _vw * 0.12) {
				setProgrammaticScroll(_x - _vw * 0.8);
			}
		} else {
			setProgrammaticScroll(_x - _vw / 2);
		}
	});

	function handleScroll() {
		if (!scrollerEl) return;
		if (performance.now() < suppressScrollEventUntil) return;
		if (Math.abs(scrollerEl.scrollLeft - lastAutoScrollLeft) <= 2) return;
		// User manually scrolled -> pause auto-follow
		if (isPlaying && followPlayhead) {
			followPlayhead = false;
		}
	}

	// --- Zoom Helpers (Anchor-Preserving) ---
	async function applyZoom(nextPxPerSec: number, anchorViewportX: number = viewportWidth / 2) {
		if (!scrollerEl) {
			userPxPerSec = Math.max(minPxPerSec, Math.min(MAX_PX_PER_SEC, nextPxPerSec));
			return;
		}
		const oldPxPerSec = pxPerSec;
		const clamped = Math.max(minPxPerSec, Math.min(MAX_PX_PER_SEC, nextPxPerSec));
		if (Math.abs(clamped - oldPxPerSec) < 0.1) return;

		const timeAtAnchor = Math.max(
			0,
			Math.min(duration, (scrollerEl.scrollLeft + anchorViewportX - PAD_LEFT) / oldPxPerSec)
		);
		userPxPerSec = clamped;
		await tick();
		const newX = PAD_LEFT + timeAtAnchor * clamped;
		setProgrammaticScroll(newX - anchorViewportX);
	}

	function zoomIn() {
		applyZoom(pxPerSec * 1.28);
	}

	function zoomOut() {
		applyZoom(pxPerSec / 1.28);
	}

	function zoomFit() {
		followPlayhead = true;
		applyZoom(fitPxPerSec, viewportWidth / 2);
		tick().then(() => setProgrammaticScroll(0));
	}

	// --- Desktop Wheel (Normal = Horizontal Scroll, Ctrl/Cmd = Zoom) & Mobile Pinch Zoom ---
	onMount(() => {
		const el = scrollerEl;
		if (!el) return;

		function onWheel(e: WheelEvent) {
			if (!el) return;
			if (e.ctrlKey || e.metaKey) {
				e.preventDefault();
				const rect = el.getBoundingClientRect();
				const anchorX = e.clientX - rect.left;
				const factor = Math.exp(-e.deltaY * 0.004);
				applyZoom(pxPerSec * factor, anchorX);
				return;
			}
			// Normal mouse wheel scrolls horizontally
			if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
				const maxScroll = Math.max(0, contentWidth - viewportWidth);
				if (maxScroll > 0) {
					e.preventDefault();
					if (isPlaying && followPlayhead) {
						followPlayhead = false;
					}
					el.scrollLeft += e.deltaY;
				}
			}
		}

		let pinchActive = false;
		let pinchStartDist = 0;
		let pinchStartPxPerSec = BASE_PX_PER_SEC;
		let pinchAnchorTime = 0;
		let pinchMidViewportX = 0;

		function getTouchDistance(t1: Touch, t2: Touch): number {
			const dx = t1.clientX - t2.clientX;
			const dy = t1.clientY - t2.clientY;
			return Math.hypot(dx, dy);
		}

		function onTouchStart(e: TouchEvent) {
			if (!el) return;
			if (e.touches.length === 2) {
				pinchActive = true;
				pinchStartDist = Math.max(10, getTouchDistance(e.touches[0], e.touches[1]));
				pinchStartPxPerSec = pxPerSec;
				const rect = el.getBoundingClientRect();
				const midClientX = (e.touches[0].clientX + e.touches[1].clientX) / 2;
				pinchMidViewportX = midClientX - rect.left;
				pinchAnchorTime = Math.max(
					0,
					Math.min(duration, (el.scrollLeft + pinchMidViewportX - PAD_LEFT) / pxPerSec)
				);
				if (isPlaying && followPlayhead) {
					followPlayhead = false;
				}
			}
		}

		function onTouchMove(e: TouchEvent) {
			if (!el || !pinchActive || e.touches.length !== 2) return;
			e.preventDefault();
			const dist = getTouchDistance(e.touches[0], e.touches[1]);
			const scale = dist / pinchStartDist;
			const targetPx = Math.max(minPxPerSec, Math.min(MAX_PX_PER_SEC, pinchStartPxPerSec * scale));
			userPxPerSec = targetPx;
			const rect = el.getBoundingClientRect();
			const midViewportX = (e.touches[0].clientX + e.touches[1].clientX) / 2 - rect.left;
			const targetScroll = PAD_LEFT + pinchAnchorTime * targetPx - midViewportX;
			requestAnimationFrame(() => setProgrammaticScroll(targetScroll));
		}

		function onTouchEnd(e: TouchEvent) {
			if (e.touches.length < 2) {
				pinchActive = false;
			}
		}

		el.addEventListener('wheel', onWheel, { passive: false });
		el.addEventListener('touchstart', onTouchStart, { passive: true });
		el.addEventListener('touchmove', onTouchMove, { passive: false });
		el.addEventListener('touchend', onTouchEnd, { passive: true });
		el.addEventListener('touchcancel', onTouchEnd, { passive: true });

		return () => {
			el.removeEventListener('wheel', onWheel);
			el.removeEventListener('touchstart', onTouchStart);
			el.removeEventListener('touchmove', onTouchMove);
			el.removeEventListener('touchend', onTouchEnd);
			el.removeEventListener('touchcancel', onTouchEnd);
		};
	});

	// --- Tap/Click Seeking (coexists cleanly with horizontal scroll & pinch) ---
	let pointerDownX = 0;
	let pointerDownY = 0;
	let pointerMoved = false;
	let pointerType = 'mouse';

	function getTimeFromClientX(clientX: number): number {
		if (!scrollerEl) return 0;
		const rect = scrollerEl.getBoundingClientRect();
		const offsetX = clientX - rect.left + scrollerEl.scrollLeft - PAD_LEFT;
		return Math.max(0, Math.min(duration, offsetX / pxPerSec));
	}

	function handlePointerDown(e: PointerEvent) {
		pointerDownX = e.clientX;
		pointerDownY = e.clientY;
		pointerMoved = false;
		pointerType = e.pointerType;
	}

	function handlePointerMove(e: PointerEvent) {
		if (Math.hypot(e.clientX - pointerDownX, e.clientY - pointerDownY) > 6) {
			pointerMoved = true;
		}
	}

	function handlePointerUp(e: PointerEvent) {
		if (pointerMoved) return;
		if (pointerType === 'mouse' && e.button !== 0) return;
		onSeek(getTimeFromClientX(e.clientX));
	}
</script>

<div class="middle-shelf" bind:this={containerEl} bind:clientWidth={containerWidth}>
	<!-- Legend, Curve Toggles & Zoom Controls -->
	<header class="legend-bar">
		<div class="legend-left">
			<div class="legend-title">
				<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#94a3b8" stroke-width="2">
					<path d="M3 3v18h18" />
					<path d="M19 9l-5 5-4-4-3 3" />
				</svg>
				<span>TIMELINE</span>
			</div>

			<div class="legend-chips" role="group" aria-label="Toggle phonetic curve visibility">
				<button
					type="button"
					class="legend-chip"
					class:active={showMasterVol}
					onclick={() => (showMasterVol = !showMasterVol)}
					title="Toggle Master Volume curve"
				>
					<span class="swatch-solid blue"></span>
					<span class="chip-label">Master Vol</span>
				</button>

				<button
					type="button"
					class="legend-chip"
					class:active={showAttemptVol && !!comparisonReference}
					class:disabled={!comparisonReference}
					onclick={() => {
						if (comparisonReference) showAttemptVol = !showAttemptVol;
					}}
					title={comparisonReference ? 'Toggle Attempt Volume curve' : 'No attempt recorded yet'}
				>
					<span class="swatch-dashed blue"></span>
					<span class="chip-label">Attempt Vol</span>
				</button>

				<button
					type="button"
					class="legend-chip"
					class:active={showMasterPitch}
					onclick={() => (showMasterPitch = !showMasterPitch)}
					title="Toggle Master Pitch (F0) contour"
				>
					<span class="swatch-solid orange"></span>
					<span class="chip-label">Master Pitch</span>
				</button>

				<button
					type="button"
					class="legend-chip"
					class:active={showAttemptPitch && !!comparisonReference}
					class:disabled={!comparisonReference}
					onclick={() => {
						if (comparisonReference) showAttemptPitch = !showAttemptPitch;
					}}
					title={comparisonReference ? 'Toggle Attempt Pitch (F0) contour' : 'No attempt recorded yet'}
				>
					<span class="swatch-dashed orange"></span>
					<span class="chip-label">Attempt Pitch</span>
				</button>
			</div>
		</div>

		<div class="timeline-controls">
			{#if isPlaying && !followPlayhead}
				<button
					type="button"
					class="follow-btn"
					onclick={resumeFollow}
					title="Re-center playhead and resume auto-scroll"
				>
					Follow
				</button>
			{/if}

			<div class="zoom-group" role="group" aria-label="Timeline zoom controls">
				<button type="button" class="zoom-btn" onclick={zoomOut} title="Zoom out (Ctrl + scroll)">−</button>
				<span class="zoom-readout" title="Pinch on mobile or Ctrl + scroll on desktop">{zoomPercent}%</span>
				<button type="button" class="zoom-btn" onclick={zoomIn} title="Zoom in (Ctrl + scroll)">+</button>
				<button type="button" class="zoom-btn zoom-fit" onclick={zoomFit} title="Fit full clip">Fit</button>
			</div>
		</div>
	</header>

	<!-- Viewport: Pinned Y-Axis + Horizontally Scrollable Canvas -->
	<div class="timeline-viewport">
		<!-- Pinned Left Y-Axis -->
		<svg
			class="y-axis-pinned"
			width={yAxisWidth}
			height={svgHeight}
			viewBox={`0 0 ${yAxisWidth} ${svgHeight}`}
			aria-hidden="true"
		>
			<rect width={yAxisWidth} height={svgHeight} fill="#0e1018" />
			<line x1={yAxisWidth - 0.5} y1="0" x2={yAxisWidth - 0.5} y2={svgHeight} stroke="#1e2436" stroke-width="1" />

			<!-- Pitch Y-Axis Labels -->
			{#each [minPitch, (minPitch + maxPitch) / 2, maxPitch] as pitchVal}
				{@const norm = maxPitch > minPitch ? (pitchVal - minPitch) / (maxPitch - minPitch) : 0.5}
				{@const y = pitchBottom - norm * (pitchBottom - pitchTop)}
				<text
					x={yAxisWidth - 6}
					y={y + 3}
					fill="#fb923c"
					fill-opacity="0.82"
					font-size={isCompact ? '8' : '9'}
					font-family="monospace"
					text-anchor="end"
				>
					{Math.round(pitchVal)}{isCompact ? '' : 'Hz'}
				</text>
			{/each}

			<!-- Volume Y-Axis Labels -->
			{#each [0, maxRms / 2, maxRms] as rmsVal}
				{@const norm = maxRms > 0 ? rmsVal / maxRms : 0.5}
				{@const y = volBottom - norm * (volBottom - volTop)}
				<text
					x={yAxisWidth - 6}
					y={y + 3}
					fill="#38bdf8"
					fill-opacity="0.82"
					font-size={isCompact ? '8' : '9'}
					font-family="monospace"
					text-anchor="end"
				>
					{(rmsVal * 100).toFixed(0)}%
				</text>
			{/each}

			<!-- Subtle zone headers -->
			<text
				x={yAxisWidth - 6}
				y={pitchTop - 5}
				fill="#fb923c"
				fill-opacity="0.55"
				font-size="7.5"
				font-weight="700"
				letter-spacing="0.5"
				text-anchor="end"
			>
				F0
			</text>
			<text
				x={yAxisWidth - 6}
				y={volTop - 3}
				fill="#38bdf8"
				fill-opacity="0.55"
				font-size="7.5"
				font-weight="700"
				letter-spacing="0.5"
				text-anchor="end"
			>
				VOL
			</text>
		</svg>

		<!-- Scrollable Track Area -->
		<div
			class="canvas-scroller"
			role="slider"
			tabindex="0"
			aria-label="Scrollable phonetic timeline"
			aria-valuemin="0"
			aria-valuemax={duration}
			aria-valuenow={currentTime}
			bind:this={scrollerEl}
			onscroll={handleScroll}
			onpointerdown={handlePointerDown}
			onpointermove={handlePointerMove}
			onpointerup={handlePointerUp}
			onkeydown={(e) => {
				if (e.key === 'ArrowLeft') onSeek(Math.max(0, currentTime - 0.2));
				if (e.key === 'ArrowRight') onSeek(Math.min(duration, currentTime + 0.2));
				if (e.key === ' ') {
					e.preventDefault();
					if (isPlaying) onPause();
					else onPlay();
				}
				if (e.key === '+' || e.key === '=') zoomIn();
				if (e.key === '-') zoomOut();
			}}
		>
			<svg
				viewBox={`0 0 ${contentWidth} ${svgHeight}`}
				width={contentWidth}
				height={svgHeight}
				class="timeline-svg"
			>
				<defs>
					<linearGradient id="pitchGrad" x1="0" y1="0" x2="0" y2="1">
						<stop offset="0%" stop-color="#fb923c" stop-opacity="0.05" />
						<stop offset="100%" stop-color="#fb923c" stop-opacity="0.0" />
					</linearGradient>

					<linearGradient id="volGrad" x1="0" y1="0" x2="0" y2="1">
						<stop offset="0%" stop-color="#38bdf8" stop-opacity="0.07" />
						<stop offset="100%" stop-color="#38bdf8" stop-opacity="0.0" />
					</linearGradient>

					<linearGradient id="masterVolAreaGrad" x1="0" y1="0" x2="0" y2="1">
						<stop offset="0%" stop-color="#38bdf8" stop-opacity="0.18" />
						<stop offset="100%" stop-color="#38bdf8" stop-opacity="0.02" />
					</linearGradient>
				</defs>

				<!-- Canvas Background -->
				<rect width={contentWidth} height={svgHeight} fill="#0b0d13" />

				<!-- Pitch Zone Background -->
				<rect
					x={PAD_LEFT}
					y={pitchTop}
					width={duration * pxPerSec}
					height={pitchBottom - pitchTop}
					fill="url(#pitchGrad)"
				/>

				<!-- Volume Zone Background -->
				<rect
					x={PAD_LEFT}
					y={volTop}
					width={duration * pxPerSec}
					height={volBottom - volTop}
					fill="url(#volGrad)"
				/>

				<!-- Time Grid Lines & Time Markers -->
				{#each timeTicks as tickVal}
					{@const x = timeToX(tickVal)}
					<line
						x1={x}
						y1={pitchTop}
						x2={x}
						y2={volBottom}
						stroke="#1e2433"
						stroke-width="1"
						stroke-dasharray="3 3"
					/>
					<text
						x={x}
						y={svgHeight - 6}
						fill="#64748b"
						font-size={isCompact ? '8.5' : '9.5'}
						font-family="monospace"
						text-anchor="middle"
					>
						{tickVal.toFixed(timeStep < 1 ? 2 : 1)}s
					</text>
				{/each}

				<!-- Pitch Y-Axis Grid Lines -->
				{#each [minPitch, (minPitch + maxPitch) / 2, maxPitch] as pitchVal}
					{@const norm = maxPitch > minPitch ? (pitchVal - minPitch) / (maxPitch - minPitch) : 0.5}
					{@const y = pitchBottom - norm * (pitchBottom - pitchTop)}
					<line
						x1={PAD_LEFT}
						y1={y}
						x2={PAD_LEFT + duration * pxPerSec}
						y2={y}
						stroke="#fb923c"
						stroke-opacity="0.12"
						stroke-width="0.75"
					/>
				{/each}

				<!-- Volume Y-Axis Grid Lines -->
				{#each [0, maxRms / 2, maxRms] as rmsVal}
					{@const norm = maxRms > 0 ? rmsVal / maxRms : 0.5}
					{@const y = volBottom - norm * (volBottom - volTop)}
					<line
						x1={PAD_LEFT}
						y1={y}
						x2={PAD_LEFT + duration * pxPerSec}
						y2={y}
						stroke="#38bdf8"
						stroke-opacity="0.1"
						stroke-width="0.75"
					/>
				{/each}

				<!-- 1. Master Volume Area & Line -->
				{#if showMasterVol && masterVolPts}
					<path d={masterVolArea} fill="url(#masterVolAreaGrad)" />
					<polyline
						points={masterVolPts}
						fill="none"
						stroke="#38bdf8"
						stroke-width="2"
						stroke-linecap="round"
						stroke-linejoin="round"
						opacity="0.92"
					/>
				{/if}

				<!-- 2. Attempt Volume Line -->
				{#if showAttemptVol && comparisonReference && attemptVolPts}
					<polyline
						points={attemptVolPts}
						fill="none"
						stroke="#38bdf8"
						stroke-width="2"
						stroke-dasharray="4 4"
						stroke-linecap="round"
						stroke-linejoin="round"
						opacity="0.95"
					/>
				{/if}

				<!-- 3. Master Pitch Line -->
				{#if showMasterPitch && masterPitchPath}
					<path
						d={masterPitchPath}
						fill="none"
						stroke="#fb923c"
						stroke-width="2.5"
						stroke-linecap="round"
						stroke-linejoin="round"
						opacity="0.95"
						style="filter: drop-shadow(0 0 4px rgba(251, 146, 60, 0.4));"
					/>
				{/if}

				<!-- 4. Attempt Pitch Line -->
				{#if showAttemptPitch && comparisonReference && attemptPitchPath}
					<path
						d={attemptPitchPath}
						fill="none"
						stroke="#fb923c"
						stroke-width="2.5"
						stroke-dasharray="5 4"
						stroke-linecap="round"
						stroke-linejoin="round"
						opacity="0.95"
						style="filter: drop-shadow(0 0 4px rgba(251, 146, 60, 0.4));"
					/>
				{/if}

				<!-- Anchor ticks behind word pills -->
				{#each packedWords.items as item (`tick-${item.index}`)}
					{@const isActive = currentTime >= item.word.start && currentTime <= item.word.end}
					<line
						x1={item.anchorX}
						y1={item.tagY + item.tagHeight}
						x2={item.anchorX}
						y2={pitchTop}
						stroke={isActive ? '#38bdf8' : '#2a3248'}
						stroke-width={isActive ? '1.5' : '1'}
						stroke-opacity={isActive ? '1' : '0.65'}
						stroke-dasharray={isActive ? '' : '2 2'}
					/>
					<circle
						cx={item.anchorX}
						cy={pitchTop}
						r={isActive ? '3' : '2'}
						fill={isActive ? '#38bdf8' : '#334155'}
					/>
				{/each}

				<!-- Multi-Lane Non-Overlapping Word Flag Pills -->
				{#each packedWords.items as item (`word-${item.index}`)}
					{@const isActive = currentTime >= item.word.start && currentTime <= item.word.end}
					<!-- svelte-ignore a11y_click_events_have_key_events -->
					<!-- svelte-ignore a11y_no_static_element_interactions -->
					<g
						class="word-tag"
						class:active={isActive}
						onclick={(e) => {
							e.stopPropagation();
							onSeek(item.word.end);
						}}
						style="cursor: pointer;"
					>
						<rect
							x={item.tagStartX}
							y={item.tagY}
							width={item.tagW}
							height={item.tagHeight}
							rx="4"
							fill={isActive ? '#38bdf8' : '#141824'}
							stroke={isActive ? '#38bdf8' : '#242d40'}
							stroke-width="1"
							style={isActive ? 'filter: drop-shadow(0 0 8px rgba(56, 189, 248, 0.5));' : ''}
						/>
						<text
							x={item.tagStartX + item.tagW / 2}
							y={item.tagY + item.tagHeight / 2 + 0.5}
							text-anchor="middle"
							dominant-baseline="central"
							fill={isActive ? '#090a0f' : '#cbd5e1'}
							font-size={isCompact ? '9.5' : '10.5'}
							font-weight={isActive ? '700' : '500'}
						>
							{item.word.word}
						</text>
					</g>
				{/each}

				<!-- Vertical Playhead Cursor & Real-Time Timestamp Badge -->
				<g class="playhead-group" pointer-events="none">
					<line
						x1={cursorX}
						y1="0"
						x2={cursorX}
						y2={svgHeight - 14}
						stroke="#ffffff"
						stroke-width="2"
						style="filter: drop-shadow(0 0 5px rgba(255, 255, 255, 0.8));"
					/>
					<polygon
						points={`${cursorX - 5},${svgHeight - 14} ${cursorX + 5},${svgHeight - 14} ${cursorX},${svgHeight - 20}`}
						fill="#ffffff"
					/>
					<rect
						x={pillX}
						y="2"
						width="44"
						height="16"
						rx="3"
						fill="#38bdf8"
						style="filter: drop-shadow(0 2px 6px rgba(0,0,0,0.6));"
					/>
					<text
						x={pillX + 22}
						y="10.5"
						text-anchor="middle"
						dominant-baseline="central"
						fill="#090a0f"
						font-size="9"
						font-weight="700"
						font-family="monospace"
					>
						{currentTime.toFixed(2)}s
					</text>
				</g>
			</svg>
		</div>
	</div>
</div>

<style>
	.middle-shelf {
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 12px;
		overflow: hidden;
		display: flex;
		flex-direction: column;
		user-select: none;
		box-shadow: 0 4px 20px rgba(0, 0, 0, 0.25);
	}

	.legend-bar {
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 8px 12px;
		background: #141722;
		border-bottom: 1px solid #1e2029;
		gap: 10px;
		flex-wrap: wrap;
	}

	.legend-left {
		display: flex;
		align-items: center;
		gap: 10px;
		min-width: 0;
		flex: 1;
	}

	.legend-title {
		display: flex;
		align-items: center;
		gap: 6px;
		color: #94a3b8;
		font-size: 11px;
		font-weight: 700;
		letter-spacing: 1px;
		text-transform: uppercase;
		flex-shrink: 0;
	}

	.legend-chips {
		display: flex;
		align-items: center;
		gap: 6px;
		flex-wrap: wrap;
		min-width: 0;
	}

	.legend-chip {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		background: #0d0f17;
		border: 1px solid #222738;
		border-radius: 6px;
		padding: 4px 9px;
		color: #64748b;
		font-size: 11px;
		font-weight: 600;
		cursor: pointer;
		transition: all 0.15s ease;
		white-space: nowrap;
	}

	.legend-chip:hover:not(.disabled) {
		background: #181d2c;
		border-color: #333d56;
		color: #cbd5e1;
	}

	.legend-chip.active {
		background: #181f30;
		border-color: #2e3c5a;
		color: #f1f5f9;
	}

	.legend-chip.disabled {
		opacity: 0.35;
		cursor: not-allowed;
	}

	.chip-label {
		font-size: 11px;
		font-weight: 600;
	}

	.timeline-controls {
		display: flex;
		align-items: center;
		gap: 8px;
		flex-shrink: 0;
	}

	.follow-btn {
		padding: 4px 10px;
		border-radius: 6px;
		border: 1px solid #38bdf8;
		background: rgba(56, 189, 248, 0.16);
		color: #38bdf8;
		font-size: 11px;
		font-weight: 700;
		cursor: pointer;
		transition: background 0.15s ease;
	}

	.follow-btn:hover {
		background: #38bdf8;
		color: #090a0f;
	}

	.zoom-group {
		display: inline-flex;
		align-items: center;
		background: #0d0f17;
		border: 1px solid #222738;
		border-radius: 7px;
		overflow: hidden;
	}

	.zoom-btn {
		background: none;
		border: none;
		color: #cbd5e1;
		font-size: 13px;
		font-weight: 700;
		padding: 4px 9px;
		cursor: pointer;
		transition: background 0.12s ease;
		line-height: 1.2;
	}

	.zoom-btn:hover {
		background: #1b2234;
		color: #fff;
	}

	.zoom-fit {
		font-size: 10.5px;
		border-left: 1px solid #222738;
		color: #94a3b8;
		padding: 5px 8px;
	}

	.zoom-readout {
		font-family: monospace;
		font-size: 10.5px;
		font-weight: 700;
		color: #94a3b8;
		min-width: 38px;
		text-align: center;
		border-left: 1px solid #222738;
		border-right: 1px solid #222738;
		padding: 4px 4px;
	}

	/* Swatches */
	.swatch-solid {
		display: inline-block;
		width: 14px;
		height: 3px;
		border-radius: 1.5px;
	}

	.swatch-solid.blue {
		background: #38bdf8;
		box-shadow: 0 0 6px rgba(56, 189, 248, 0.5);
	}

	.swatch-solid.orange {
		background: #fb923c;
		box-shadow: 0 0 6px rgba(251, 146, 60, 0.5);
	}

	.swatch-dashed {
		display: inline-block;
		width: 14px;
		height: 3px;
		background: repeating-linear-gradient(
			90deg,
			currentColor,
			currentColor 4px,
			transparent 4px,
			transparent 8px
		);
	}

	.swatch-dashed.blue {
		color: #38bdf8;
	}

	.swatch-dashed.orange {
		color: #fb923c;
	}

	/* Pinned Y-Axis + Scrollable Viewport */
	.timeline-viewport {
		display: flex;
		width: 100%;
		overflow: hidden;
		background: #0b0d13;
	}

	.y-axis-pinned {
		flex-shrink: 0;
		display: block;
		z-index: 2;
	}

	.canvas-scroller {
		flex: 1;
		min-width: 0;
		overflow-x: auto;
		overflow-y: hidden;
		-webkit-overflow-scrolling: touch;
		overscroll-behavior-x: contain;
		cursor: crosshair;
		position: relative;
		scrollbar-width: thin;
		scrollbar-color: #2b3246 #0b0d13;
	}

	.canvas-scroller::-webkit-scrollbar {
		height: 6px;
	}

	.canvas-scroller::-webkit-scrollbar-track {
		background: #0b0d13;
	}

	.canvas-scroller::-webkit-scrollbar-thumb {
		background: #2b3246;
		border-radius: 3px;
	}

	.canvas-scroller::-webkit-scrollbar-thumb:hover {
		background: #3e4866;
	}

	.timeline-svg {
		display: block;
		height: auto;
	}

	.word-tag {
		transition: transform 0.1s ease;
	}

	.word-tag:hover {
		transform: translateY(-1px);
	}

	@media (max-width: 640px) {
		.legend-bar {
			padding: 8px 10px;
			gap: 8px;
			flex-direction: column;
			align-items: stretch;
		}

		.legend-left {
			flex-direction: column;
			align-items: stretch;
			gap: 6px;
		}

		.legend-chips {
			flex-wrap: nowrap;
			overflow-x: auto;
			-webkit-overflow-scrolling: touch;
			scrollbar-width: none;
		}

		.legend-chips::-webkit-scrollbar {
			display: none;
		}

		.legend-chip {
			flex-shrink: 0;
			padding: 5px 8px;
			font-size: 10.5px;
		}

		.timeline-controls {
			justify-content: space-between;
		}

		.zoom-btn {
			padding: 5px 11px;
		}
	}
</style>
