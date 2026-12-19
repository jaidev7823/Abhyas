<script lang="ts">
	import type { ScoreData } from '$lib/types';

	let { score }: { score: ScoreData } = $props();

	function scoreColor(val: number): string {
		if (val >= 80) return '#22c55e';
		if (val >= 60) return '#fb923c';
		return '#ef4444';
	}

	function scoreGrade(val: number): string {
		if (val >= 85) return 'EXCELLENT MATCH';
		if (val >= 70) return 'GOOD TAKE';
		if (val >= 50) return 'FAIR ACCURACY';
		return 'PRACTICE NEEDED';
	}
</script>

<div class="score-card">
	<div class="overall-section">
		<div class="dial-container">
			<svg width="90" height="90" viewBox="0 0 90 90">
				<!-- Track Circle -->
				<circle cx="45" cy="45" r="38" fill="none" stroke="#1e2230" stroke-width="6" />
				<!-- Progress Circle -->
				<circle
					cx="45" cy="45" r="38"
					fill="none"
					stroke={scoreColor(score.overall)}
					stroke-width="6"
					stroke-dasharray="238.76"
					stroke-dashoffset={238.76 * (1 - Math.min(100, Math.max(0, score.overall)) / 100)}
					stroke-linecap="round"
					transform="rotate(-90 45 45)"
					style="filter: drop-shadow(0 0 8px {scoreColor(score.overall)}40);"
				/>
				<text x="45" y="42" text-anchor="middle" dominant-baseline="central" fill="#f8fafc" font-size="22" font-weight="700" font-family="monospace">
					{Math.round(score.overall)}%
				</text>
				<text x="45" y="58" text-anchor="middle" dominant-baseline="central" fill="#94a3b8" font-size="9" font-weight="600" letter-spacing="1">
					OVERALL
				</text>
			</svg>
		</div>
		<div class="grade-badge" style="color: {scoreColor(score.overall)}; border-color: {scoreColor(score.overall)}40; background: {scoreColor(score.overall)}10;">
			{scoreGrade(score.overall)}
		</div>
	</div>

	<div class="metrics-grid">
		{#each [
			{ label: 'Timing', val: score.timing, desc: 'Phoneme sync' },
			{ label: 'Pitch (F0)', val: score.pitch, desc: 'Intonation accuracy' },
			{ label: 'Rhythm', val: score.rhythm, desc: 'Cadence & stress' },
			{ label: 'Pacing', val: score.pacing, desc: 'Syllable velocity' }
		] as metric}
			<div class="metric-row">
				<div class="metric-info">
					<span class="metric-name">{metric.label}</span>
					<span class="metric-val" style="color: {scoreColor(metric.val)};">{Math.round(metric.val)}%</span>
				</div>
				<div class="metric-bar-bg">
					<div
						class="metric-bar-fill"
						style="width: {Math.min(100, Math.max(0, metric.val))}%; background: {scoreColor(metric.val)}; box-shadow: 0 0 8px {scoreColor(metric.val)}50;"
					></div>
				</div>
			</div>
		{/each}
	</div>
</div>

<style>
	.score-card {
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 12px;
		padding: 20px;
		display: flex;
		flex-direction: column;
		gap: 20px;
	}
	.overall-section {
		display: flex;
		align-items: center;
		gap: 20px;
		padding-bottom: 16px;
		border-bottom: 1px solid #1e2029;
	}
	.dial-container {
		flex-shrink: 0;
	}
	.grade-badge {
		font-size: 11px;
		font-weight: 700;
		letter-spacing: 1px;
		padding: 6px 12px;
		border-radius: 6px;
		border: 1px solid;
		text-transform: uppercase;
		font-family: monospace;
	}
	.metrics-grid {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.metric-row {
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	.metric-info {
		display: flex;
		justify-content: space-between;
		align-items: center;
	}
	.metric-name {
		color: #94a3b8;
		font-size: 12px;
		font-weight: 600;
		letter-spacing: 0.3px;
	}
	.metric-val {
		font-size: 12px;
		font-weight: 700;
		font-family: monospace;
	}
	.metric-bar-bg {
		height: 6px;
		background: #1e2230;
		border-radius: 3px;
		overflow: hidden;
	}
	.metric-bar-fill {
		height: 100%;
		border-radius: 3px;
		transition: width 0.6s cubic-bezier(0.16, 1, 0.3, 1);
	}
	@media (max-width: 640px) {
		.score-card {
			padding: 16px;
			gap: 16px;
		}
		.overall-section {
			gap: 14px;
			padding-bottom: 12px;
		}
	}
</style>

