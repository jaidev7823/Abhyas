<script lang="ts">
	import type { ReferenceData } from '$lib/types';

	interface Props {
		reference: ReferenceData;
		comparisonReference?: ReferenceData | null;
		currentTime: number;
		isPlaying: boolean;
		onSeek: (t: number) => void;
		onPlay?: () => void;
		onPause?: () => void;
	}

	let {
		reference,
		comparisonReference = null,
		currentTime,
		isPlaying,
		onSeek,
		onPlay = () => {},
		onPause = () => {},
	}: Props = $props();

	// --- Curve Visibility State ---
	let showMasterVol = $state(true);
	let showAttemptVol = $state(true);
	let showMasterPitch = $state(true);
	let showAttemptPitch = $state(true);

	// --- Layout & Dimensions ---
	let containerEl = $state<HTMLDivElement | null>(null);
	let containerWidth = $state(800);
	let isDragging = $state(false);

	const CONFIG = {
		HEIGHT: 280,
		LEFT_MARGIN: 56,
		RIGHT_MARGIN: 20,
		PITCH: { top: 68, bottom: 185, color: '#fb923c' },
		VOL: { top: 195, bottom: 255, color: '#38bdf8' }
	};

	// --- Derived Computations ---
	let duration = $derived(Math.max(0.1, reference.duration, comparisonReference?.duration ?? 0));
	let availableWidth = $derived(Math.max(320, containerWidth - CONFIG.LEFT_MARGIN - CONFIG.RIGHT_MARGIN));
	let pxPerSec = $derived(availableWidth / duration);
	let svgWidth = $derived(containerWidth || (availableWidth + CONFIG.LEFT_MARGIN + CONFIG.RIGHT_MARGIN));
	let svgHeight = CONFIG.HEIGHT;

	const timeToX = (t: number) => CONFIG.LEFT_MARGIN + Math.max(0, Math.min(duration, t)) * pxPerSec;
	let cursorX = $derived(timeToX(currentTime));

	// Pitch & RMS bounds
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
	let masterPitchPath = $derived(generatePitchPath(reference.times, reference.pitch, minPitch, maxPitch, CONFIG.PITCH.top, CONFIG.PITCH.bottom));
	let masterVolPts = $derived(generatePoints(reference.times, reference.rms, maxRms, CONFIG.VOL.top, CONFIG.VOL.bottom));
	let masterVolArea = $derived(generateAreaPath(reference.times, reference.rms, maxRms, CONFIG.VOL.top, CONFIG.VOL.bottom));

	// Attempt Paths
	let attemptPitchPath = $derived(
		comparisonReference
			? generatePitchPath(comparisonReference.times, comparisonReference.pitch, minPitch, maxPitch, CONFIG.PITCH.top, CONFIG.PITCH.bottom)
			: ''
	);
	let attemptVolPts = $derived(
		comparisonReference
			? generatePoints(comparisonReference.times, comparisonReference.rms, maxRms, CONFIG.VOL.top, CONFIG.VOL.bottom)
			: ''
	);

	// Time markers (grid ticks)
	let timeStep = $derived(duration > 15 ? 2 : duration > 5 ? 1 : 0.5);
	let timeTicks = $derived.by(() => {
		const ticks: number[] = [];
		for (let t = 0; t <= duration; t += timeStep) {
			ticks.push(t);
		}
		return ticks;
	});

	// Seeking / Dragging Handlers
	function getTimeFromClientX(clientX: number): number {
		if (!containerEl) return 0;
		const rect = containerEl.getBoundingClientRect();
		const offsetX = clientX - rect.left - CONFIG.LEFT_MARGIN;
		const t = offsetX / pxPerSec;
		return Math.max(0, Math.min(duration, t));
	}

	function handlePointerDown(e: PointerEvent) {
		isDragging = true;
		(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
		const seekTime = getTimeFromClientX(e.clientX);
		onSeek(seekTime);
	}

	function handlePointerMove(e: PointerEvent) {
		if (!isDragging) return;
		const seekTime = getTimeFromClientX(e.clientX);
		onSeek(seekTime);
	}

	function handlePointerUp(e: PointerEvent) {
		if (isDragging) {
			isDragging = false;
			try {
				(e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId);
			} catch (_) {}
		}
	}
</script>

<div class="middle-shelf" bind:this={containerEl} bind:clientWidth={containerWidth}>
	<!-- Legend & Curve Toggle Bar -->
	<header class="legend-bar">
		<div class="legend-title">
			<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#94a3b8" stroke-width="2">
				<path d="M3 3v18h18" />
				<path d="M19 9l-5 5-4-4-3 3" />
			</svg>
			<span>PHONETIC TIMELINE</span>
		</div>

		<div class="legend-chips" role="group" aria-label="Toggle phonetic curve visibility">
			<!-- Master Volume Chip -->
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

			<!-- Attempt Volume Chip -->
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

			<!-- Master Pitch Chip -->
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

			<!-- Attempt Pitch Chip -->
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
	</header>

	<!-- SVG Phonetic Canvas -->
	<div
		class="canvas-container"
		role="slider"
		tabindex="0"
		aria-label="Interactive timeline canvas"
		aria-valuemin="0"
		aria-valuemax={duration}
		aria-valuenow={currentTime}
		onpointerdown={handlePointerDown}
		onpointermove={handlePointerMove}
		onpointerup={handlePointerUp}
		onpointercancel={handlePointerUp}
		onkeydown={(e) => {
			if (e.key === 'ArrowLeft') onSeek(Math.max(0, currentTime - 0.2));
			if (e.key === 'ArrowRight') onSeek(Math.min(duration, currentTime + 0.2));
			if (e.key === ' ') {
				e.preventDefault();
				if (isPlaying) onPause();
				else onPlay();
			}
		}}
	>
		<svg
			viewBox={`0 0 ${svgWidth} ${svgHeight}`}
			width={svgWidth}
			height={svgHeight}
			class="timeline-svg"
		>
			<defs>
				<!-- Pitch background gradient -->
				<linearGradient id="pitchGrad" x1="0" y1="0" x2="0" y2="1">
					<stop offset="0%" stop-color="#fb923c" stop-opacity="0.04" />
					<stop offset="100%" stop-color="#fb923c" stop-opacity="0.0" />
				</linearGradient>

				<!-- Volume background gradient -->
				<linearGradient id="volGrad" x1="0" y1="0" x2="0" y2="1">
					<stop offset="0%" stop-color="#38bdf8" stop-opacity="0.06" />
					<stop offset="100%" stop-color="#38bdf8" stop-opacity="0.0" />
				</linearGradient>

				<!-- Master Volume Fill -->
				<linearGradient id="masterVolAreaGrad" x1="0" y1="0" x2="0" y2="1">
					<stop offset="0%" stop-color="#38bdf8" stop-opacity="0.18" />
					<stop offset="100%" stop-color="#38bdf8" stop-opacity="0.02" />
				</linearGradient>
			</defs>

			<!-- Canvas Background -->
			<rect width={svgWidth} height={svgHeight} fill="#0b0d13" />

			<!-- Pitch Zone Background -->
			<rect
				x={CONFIG.LEFT_MARGIN}
				y={CONFIG.PITCH.top}
				width={availableWidth}
				height={CONFIG.PITCH.bottom - CONFIG.PITCH.top}
				fill="url(#pitchGrad)"
			/>

			<!-- Volume Zone Background -->
			<rect
				x={CONFIG.LEFT_MARGIN}
				y={CONFIG.VOL.top}
				width={availableWidth}
				height={CONFIG.VOL.bottom - CONFIG.VOL.top}
				fill="url(#volGrad)"
			/>

			<!-- Time Grid Lines & Time Markers -->
			{#each timeTicks as tick}
				{@const x = timeToX(tick)}
				<line
					x1={x}
					y1={CONFIG.PITCH.top}
					x2={x}
					y2={CONFIG.VOL.bottom}
					stroke="#1e2433"
					stroke-width="1"
					stroke-dasharray="3 3"
				/>
				<text
					x={x}
					y={svgHeight - 6}
					fill="#64748b"
					font-size="9.5"
					font-family="monospace"
					text-anchor="middle"
				>
					{tick.toFixed(1)}s
				</text>
			{/each}

			<!-- Pitch Y-Axis Grid Lines & Labels -->
			{#each [minPitch, (minPitch + maxPitch) / 2, maxPitch] as pitchVal, i}
				{@const norm = maxPitch > minPitch ? (pitchVal - minPitch) / (maxPitch - minPitch) : 0.5}
				{@const y = CONFIG.PITCH.bottom - norm * (CONFIG.PITCH.bottom - CONFIG.PITCH.top)}
				<line
					x1={CONFIG.LEFT_MARGIN}
					y1={y}
					x2={CONFIG.LEFT_MARGIN + availableWidth}
					y2={y}
					stroke="#fb923c"
					stroke-opacity="0.12"
					stroke-width="0.75"
				/>
				<text
					x={CONFIG.LEFT_MARGIN - 8}
					y={y + 3}
					fill="#fb923c"
					fill-opacity="0.6"
					font-size="9"
					font-family="monospace"
					text-anchor="end"
				>
					{Math.round(pitchVal)}Hz
				</text>
			{/each}

			<!-- Volume Y-Axis Grid Lines & Labels -->
			{#each [0, maxRms / 2, maxRms] as rmsVal, i}
				{@const norm = maxRms > 0 ? rmsVal / maxRms : 0.5}
				{@const y = CONFIG.VOL.bottom - norm * (CONFIG.VOL.bottom - CONFIG.VOL.top)}
				<line
					x1={CONFIG.LEFT_MARGIN}
					y1={y}
					x2={CONFIG.LEFT_MARGIN + availableWidth}
					y2={y}
					stroke="#38bdf8"
					stroke-opacity="0.1"
					stroke-width="0.75"
				/>
				<text
					x={CONFIG.LEFT_MARGIN - 8}
					y={y + 3}
					fill="#38bdf8"
					fill-opacity="0.6"
					font-size="9"
					font-family="monospace"
					text-anchor="end"
				>
					{(rmsVal * 100).toFixed(0)}%
				</text>
			{/each}

			<!-- Section Labels on Left Margin -->
			<text
				x="16"
				y={(CONFIG.PITCH.top + CONFIG.PITCH.bottom) / 2}
				fill="#fb923c"
				fill-opacity="0.75"
				font-size="8.5"
				font-weight="700"
				letter-spacing="1"
				text-anchor="middle"
				transform={`rotate(-90, 16, ${(CONFIG.PITCH.top + CONFIG.PITCH.bottom) / 2})`}
			>
				PITCH (F0)
			</text>

			<text
				x="16"
				y={(CONFIG.VOL.top + CONFIG.VOL.bottom) / 2}
				fill="#38bdf8"
				fill-opacity="0.75"
				font-size="8.5"
				font-weight="700"
				letter-spacing="1"
				text-anchor="middle"
				transform={`rotate(-90, 16, ${(CONFIG.VOL.top + CONFIG.VOL.bottom) / 2})`}
			>
				VOL (RMS)
			</text>

			<!-- 1. Master Volume Area & Line (Solid Blue #38bdf8) -->
			{#if showMasterVol && masterVolPts}
				<path d={masterVolArea} fill="url(#masterVolAreaGrad)" />
				<polyline
					points={masterVolPts}
					fill="none"
					stroke="#38bdf8"
					stroke-width="2"
					stroke-linecap="round"
					stroke-linejoin="round"
					opacity="0.9"
				/>
			{/if}

			<!-- 2. Attempt Volume Line (Dotted/Dashed Blue #38bdf8, stroke-dasharray="4 4") -->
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

			<!-- 3. Master Pitch Line (Solid Orange #fb923c) -->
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

			<!-- 4. Attempt Pitch Line (Dotted/Dashed Orange #fb923c, stroke-dasharray="5 4") -->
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

			<!-- Staggered Word Flag Tags (Anchored to word.end) -->
			{#each reference.words as word, i}
    {@const lane = i % 2}
    {@const tagY = lane === 0 ? 8 : 32}
    {@const tagHeight = 18}
    {@const tagEndAnchorX = timeToX(word.end)}
    {@const tagW = Math.max(34, word.word.length * 7.2 + 14)}
    {@const tagStartX = tagEndAnchorX - tagW}
    {@const isActive = currentTime >= word.start && currentTime <= word.end}

    <!-- Anchor tick line down to pitch area top from word.end -->
    <line
        x1={tagEndAnchorX}
        y1={tagY + tagHeight}
        x2={tagEndAnchorX}
        y2={CONFIG.PITCH.top}
        stroke={isActive ? '#38bdf8' : '#2a3248'}
        stroke-width={isActive ? '1.5' : '1'}
        stroke-dasharray={isActive ? '' : '2 2'}
    />
    <circle
        cx={tagEndAnchorX}
        cy={CONFIG.PITCH.top}
        r={isActive ? '3' : '2'}
        fill={isActive ? '#38bdf8' : '#334155'}
    />

    <!-- Word Flag Tag Pill -->
    <!-- svelte-ignore a11y_click_events_have_key_events -->
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <g
        class="word-tag"
        class:active={isActive}
        onclick={(e) => {
            e.stopPropagation();
            onSeek(word.end);
        }}
        style="cursor: pointer;"
    >
        <rect
            x={tagStartX}
            y={tagY}
            width={tagW}
            height={tagHeight}
            rx="4"
            fill={isActive ? '#38bdf8' : '#141824'}
            stroke={isActive ? '#38bdf8' : '#242d40'}
            stroke-width="1"
            style={isActive ? 'filter: drop-shadow(0 0 8px rgba(56, 189, 248, 0.5));' : ''}
        />
        <text
            x={tagStartX + tagW / 2}
            y={tagY + tagHeight / 2 + 1}
            text-anchor="middle"
            dominant-baseline="central"
            fill={isActive ? '#090a0f' : '#cbd5e1'}
            font-size="10.5"
            font-weight={isActive ? '700' : '500'}
        >
            {word.word}
        </text>
    </g>
			{/each}

			<!-- Vertical Playhead Cursor & Real-Time Timestamp Badge -->
			<g class="playhead-group">
				<!-- Vertical Playhead Line -->
				<line
					x1={cursorX}
					y1="0"
					x2={cursorX}
					y2={svgHeight - 14}
					stroke="#ffffff"
					stroke-width="2"
					style="filter: drop-shadow(0 0 5px rgba(255, 255, 255, 0.8));"
				/>

				<!-- Bottom anchor needle -->
				<polygon
					points={`${cursorX - 5},${svgHeight - 14} ${cursorX + 5},${svgHeight - 14} ${cursorX},${svgHeight - 20}`}
					fill="#ffffff"
				/>

				<!-- Top Timestamp Badge Pill -->
				<rect
					x={cursorX - 22}
					y="2"
					width="44"
					height="16"
					rx="3"
					fill="#38bdf8"
					style="filter: drop-shadow(0 2px 6px rgba(0,0,0,0.6));"
				/>
				<text
					x={cursorX}
					y="11"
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
		padding: 10px 16px;
		background: #141722;
		border-bottom: 1px solid #1e2029;
		gap: 12px;
		flex-wrap: wrap;
	}

	.legend-title {
		display: flex;
		align-items: center;
		gap: 8px;
		color: #94a3b8;
		font-size: 11px;
		font-weight: 700;
		letter-spacing: 1px;
		text-transform: uppercase;
	}

	.legend-chips {
		display: flex;
		align-items: center;
		gap: 8px;
		flex-wrap: wrap;
	}

	.legend-chip {
		display: inline-flex;
		align-items: center;
		gap: 7px;
		background: #0d0f17;
		border: 1px solid #222738;
		border-radius: 6px;
		padding: 4px 10px;
		color: #64748b;
		font-size: 11px;
		font-weight: 600;
		cursor: pointer;
		transition: all 0.15s ease;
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

	/* Swatches */
	.swatch-solid {
		display: inline-block;
		width: 16px;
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
		width: 16px;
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

	.canvas-container {
		width: 100%;
		overflow-x: hidden;
		overflow-y: hidden;
		position: relative;
		cursor: crosshair;
		touch-action: none;
	}

	.timeline-svg {
		display: block;
		width: 100%;
		height: 280px;
	}

	.word-tag {
		transition: transform 0.1s ease;
	}

	.word-tag:hover {
		transform: translateY(-1px);
	}
</style>
