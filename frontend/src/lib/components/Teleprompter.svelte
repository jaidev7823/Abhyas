<script lang="ts">
	import type { ReferenceData } from '$lib/types';

	interface Props {
		reference: ReferenceData;
		currentTime: number;
		liveMicLevel: number;
	}

	let { reference, currentTime, liveMicLevel }: Props = $props();

	// Precomputed so the per-frame lookups stay cheap
	const maxRms = $derived(Math.max(0.0001, ...reference.rms));
	const maxPitch = $derived(Math.max(1, ...reference.pitch));

	function frameIndexAt(t: number): number {
		const times = reference.times;
		if (!times.length) return -1;
		let lo = 0;
		let hi = times.length - 1;
		while (lo < hi) {
			const mid = (lo + hi) >> 1;
			if (times[mid] < t) lo = mid + 1;
			else hi = mid;
		}
		return lo;
	}

	let frameIndex = $derived(frameIndexAt(currentTime));
	let targetLevel = $derived(
		frameIndex >= 0 ? Math.min(1, (reference.rms[frameIndex] ?? 0) / maxRms) : 0
	);
	let targetPitch = $derived(frameIndex >= 0 ? (reference.pitch[frameIndex] ?? 0) : 0);
	let pitchLevel = $derived(targetPitch > 0 ? Math.min(1, targetPitch / maxPitch) : 0);
	let inPause = $derived(frameIndex >= 0 ? Boolean(reference.pause_mask[frameIndex]) : false);

	let wordIndex = $derived.by(() => {
		const words = reference.words;
		let lo = 0;
		let hi = words.length;
		while (lo < hi) {
			const mid = (lo + hi) >> 1;
			if (words[mid].start <= currentTime) lo = mid + 1;
			else hi = mid;
		}
		return lo - 1;
	});

	let currentWord = $derived(reference.words[wordIndex] ?? null);
	let previousWords = $derived(
		reference.words.slice(Math.max(0, wordIndex - 3), Math.max(0, wordIndex))
	);
	let nextWords = $derived(reference.words.slice(wordIndex + 1, wordIndex + 5));
	let sentenceText = $derived(
		reference.sentences?.find((s) => currentTime >= s.start && currentTime <= s.end)?.text ?? ''
	);
	let nextWordIn = $derived.by(() => {
		const next = reference.words[wordIndex + 1];
		return next ? Math.max(0, next.start - currentTime) : 0;
	});

	let liveLevel = $derived(Math.min(1, Math.max(0, liveMicLevel)));
	let volumeHint = $derived.by(() => {
		if (liveLevel < 0.02) return 'no mic signal';
		const diff = liveLevel - targetLevel;
		if (diff < -0.2) return 'louder';
		if (diff > 0.3) return 'softer';
		return 'on level';
	});
	let progress = $derived(
		reference.duration > 0 ? Math.min(1, currentTime / reference.duration) : 0
	);
</script>

<section class="prompter" aria-label="Recording teleprompter">
	<div class="prompter-head">
		<span class="rec-dot"></span>
		<span class="rec-label">RECORDING</span>
		<span class="timecode">{currentTime.toFixed(2)}s / {reference.duration.toFixed(1)}s</span>
	</div>

	<div class="prompter-progress" aria-hidden="true">
		<span style="transform: scaleX({progress})"></span>
	</div>

	<div class="prompt-stage">
		<div class="prompt-prev">{previousWords.map((w) => w.word).join(' ')}</div>

		<div class="prompt-now" class:pause={inPause}>
			{currentWord?.word ?? '·'}
		</div>

		<div class="prompt-next">
			{#each nextWords as w, i}
				<span class:next-first={i === 0}>{w.word}</span>
			{/each}
		</div>

		{#if sentenceText}
			<p class="prompt-sentence">{sentenceText}</p>
		{/if}
	</div>

	<div class="cue-row">
		<div class="cue cue-volume">
			<div class="cue-label-row">
				<span class="cue-label">VOLUME</span>
				<span class="cue-hint" class:good={volumeHint === 'on level'}>{volumeHint}</span>
			</div>
			<div class="meter">
				<div class="meter-track target"><span style="transform: scaleX({targetLevel})"></span></div>
				<div class="meter-track live"><span style="transform: scaleX({liveLevel})"></span></div>
			</div>
			<div class="meter-legend">
				<span class="legend-target">target</span>
				<span class="legend-live">you</span>
			</div>
		</div>

		<div class="cue cue-pitch">
			<div class="cue-label-row">
				<span class="cue-label">PITCH</span>
				<span class="pitch-value">{targetPitch > 0 ? `${Math.round(targetPitch)} Hz` : 'free'}</span>
			</div>
			<div class="meter">
				<div class="meter-track pitch"><span style="transform: scaleX({pitchLevel})"></span></div>
			</div>
		</div>

		<div class="cue cue-pause" class:active={inPause}>
			<span class="cue-label">CUE</span>
			<span class="pause-label">
				{inPause ? 'PAUSE' : nextWordIn > 0 ? `next in ${nextWordIn.toFixed(1)}s` : 'SPEAK'}
			</span>
		</div>
	</div>
</section>

<style>
	.prompter {
		display: flex;
		flex-direction: column;
		gap: 10px;
		background: #0d0f17;
		border: 1px solid #2a3350;
		border-radius: 12px;
		padding: 14px 18px 16px;
		box-shadow: 0 6px 24px rgba(0, 0, 0, 0.45);
	}

	.prompter-head {
		display: flex;
		align-items: center;
		gap: 8px;
	}

	.rec-dot {
		width: 8px;
		height: 8px;
		border-radius: 50%;
		background: #ef4444;
		box-shadow: 0 0 8px #ef4444;
	}

	.rec-label {
		font-size: 10.5px;
		font-weight: 800;
		letter-spacing: 1.5px;
		color: #f87171;
		font-family: monospace;
	}

	.timecode {
		margin-left: auto;
		font-family: monospace;
		font-size: 11.5px;
		color: #94a3b8;
	}

	.prompter-progress {
		height: 3px;
		border-radius: 2px;
		background: #1a1f2e;
		overflow: hidden;
	}

	.prompter-progress span {
		display: block;
		height: 100%;
		background: #38bdf8;
		transform-origin: left center;
	}

	.prompt-stage {
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 6px;
		padding: 8px 0 4px;
		text-align: center;
		height: 156px;
		overflow: hidden;
	}

	.prompt-prev,
	.prompt-now,
	.prompt-next {
		width: 100%;
		white-space: nowrap;
		overflow: hidden;
		text-overflow: ellipsis;
	}

	.prompt-prev {
		height: 18px;
		line-height: 18px;
		font-size: 13px;
		font-weight: 500;
		color: #3f4a63;
	}

	.prompt-now {
		display: flex;
		align-items: center;
		justify-content: center;
		height: 54px;
		font-size: 44px;
		line-height: 1;
		font-weight: 800;
		letter-spacing: -0.5px;
		color: #f8fafc;
		font-variant-numeric: tabular-nums;
	}

	.prompt-now.pause {
		color: #fbbf24;
	}

	.prompt-next {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 0 8px;
		height: 24px;
		width: min(720px, 100%);
		font-size: 15px;
		font-weight: 600;
		line-height: 24px;
		color: #6b7794;
	}

	.prompt-next span {
		overflow: hidden;
		text-overflow: ellipsis;
		text-align: center;
	}

	.prompt-next .next-first {
		color: #cbd5e1;
		font-weight: 700;
	}

	.prompt-sentence {
		margin: 6px 0 0;
		max-width: 760px;
		height: 38px;
		overflow: hidden;
		font-size: 13px;
		line-height: 1.45;
		color: #7c89a6;
	}

	.cue-row {
		display: grid;
		grid-template-columns: minmax(0, 2fr) minmax(120px, 1fr) minmax(110px, 1fr);
		gap: 12px;
	}

	.cue {
		display: flex;
		flex-direction: column;
		gap: 5px;
		background: #11141f;
		border: 1px solid #1e2436;
		border-radius: 8px;
		padding: 8px 10px;
		min-width: 0;
		height: 74px;
		overflow: hidden;
	}

	.cue-label-row {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
	}

	.cue-label {
		font-size: 9.5px;
		font-weight: 700;
		letter-spacing: 1.2px;
		color: #64748b;
		font-family: monospace;
	}

	.cue-hint {
		font-size: 10.5px;
		font-weight: 700;
		color: #fbbf24;
		text-transform: uppercase;
		letter-spacing: 0.4px;
	}

	.cue-hint.good {
		color: #22c55e;
	}

	.meter {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}

	.meter-track {
		height: 10px;
		border-radius: 3px;
		background: #1a1f2e;
		overflow: hidden;
	}

	.meter-track span {
		display: block;
		height: 100%;
		transform-origin: left center;
		will-change: transform;
	}

	.meter-track.target span {
		background: #38bdf8;
		opacity: 0.55;
	}

	.meter-track.live span {
		background: #22c55e;
	}

	.meter-track.pitch span {
		background: #fb923c;
	}

	.meter-legend {
		display: flex;
		justify-content: space-between;
		font-size: 9.5px;
		color: #4a556f;
		font-family: monospace;
	}

	.legend-target {
		color: #38bdf8;
		opacity: 0.7;
	}

	.legend-live {
		color: #22c55e;
		opacity: 0.8;
	}

	.pitch-value {
		font-size: 22px;
		font-weight: 800;
		line-height: 1;
		color: #fb923c;
		font-family: monospace;
		font-variant-numeric: tabular-nums;
	}

	.pause-label {
		font-size: 18px;
		font-weight: 800;
		letter-spacing: 1px;
		color: #94a3b8;
		font-family: monospace;
		font-variant-numeric: tabular-nums;
		white-space: nowrap;
	}

	.cue-pause.active {
		border-color: rgba(251, 191, 36, 0.55);
		background: rgba(251, 191, 36, 0.08);
	}

	.cue-pause.active .pause-label {
		color: #fbbf24;
	}

	@media (max-width: 768px) {
		.prompter {
			padding: 12px 12px 14px;
		}

		.prompt-stage {
			height: 136px;
		}

		.prompt-now {
			font-size: 34px;
			height: 44px;
		}

		.prompt-next {
			grid-template-columns: repeat(4, minmax(0, 1fr));
			font-size: 12.5px;
		}

		.cue-row {
			grid-template-columns: 1fr 1fr;
		}

		.cue-volume {
			grid-column: 1 / -1;
		}
	}
</style>
