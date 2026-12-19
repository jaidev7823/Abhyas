<script lang="ts">
	let { onFile }: { onFile: (f: File) => void } = $props();

	let dragging = $state(false);
	let inputEl: HTMLInputElement | undefined = $state();

	function handleDrop(e: DragEvent) {
		e.preventDefault();
		dragging = false;
		const file = e.dataTransfer?.files?.[0];
		if (file) onFile(file);
	}

	function handleChange(e: Event) {
		const file = (e.target as HTMLInputElement).files?.[0];
		if (file) onFile(file);
	}
</script>

<div
	class="upload-zone"
	class:dragging={dragging}
	role="button"
	tabindex="0"
	ondragover={(e) => { e.preventDefault(); dragging = true; }}
	ondragleave={() => { dragging = false; }}
	ondrop={handleDrop}
	onclick={() => inputEl?.click()}
	onkeydown={(e) => { if (e.key === 'Enter' || e.key === ' ') inputEl?.click(); }}
>
	<input
		type="file"
		accept="audio/*,video/*,.wav,.mp3,.m4a,.ogg,.flac,.mp4,.webm,.mov,.avi,.mkv"
		class="hidden"
		bind:this={inputEl}
		onchange={handleChange}
	/>
	<div class="upload-icon-container">
		<svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
			<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
			<polyline points="17 8 12 3 7 8" />
			<line x1="12" y1="3" x2="12" y2="15" />
		</svg>
	</div>
	<p class="upload-title">Import Master Audio or Video</p>
	<p class="upload-subtitle">Tap to browse or drop a file here</p>
	<div class="format-tags">
		<span>WAV</span>
		<span>MP3</span>
		<span>M4A</span>
		<span>FLAC</span>
		<span>MP4</span>
		<span>WEBM</span>
		<span>MOV</span>
	</div>
</div>

<style>
	.upload-zone {
		border: 2px dashed #1e2029;
		border-radius: 12px;
		padding: 40px 24px;
		text-align: center;
		cursor: pointer;
		transition: all 0.2s ease;
		background: #11131a;
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 6px;
	}
	.upload-zone:hover,
	.upload-zone.dragging {
		border-color: #38bdf8;
		background: #141722;
		box-shadow: 0 0 24px rgba(56, 189, 248, 0.08);
	}
	.upload-icon-container {
		width: 60px;
		height: 60px;
		border-radius: 50%;
		background: rgba(56, 189, 248, 0.08);
		border: 1px solid rgba(56, 189, 248, 0.2);
		display: flex;
		align-items: center;
		justify-content: center;
		margin-bottom: 8px;
		transition: transform 0.2s ease;
	}
	.upload-zone:hover .upload-icon-container {
		transform: translateY(-2px) scale(1.05);
	}
	.hidden {
		display: none;
	}
	.upload-title {
		margin: 0;
		color: #f1f5f9;
		font-size: 15px;
		font-weight: 600;
		letter-spacing: 0.2px;
	}
	.upload-subtitle {
		margin: 0 0 12px;
		color: #64748b;
		font-size: 13px;
	}
	.format-tags {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		justify-content: center;
	}
	.format-tags span {
		background: #181b26;
		border: 1px solid #222636;
		color: #94a3b8;
		font-size: 10px;
		font-weight: 600;
		letter-spacing: 0.5px;
		padding: 3px 8px;
		border-radius: 4px;
		font-family: monospace;
	}
	@media (max-width: 640px) {
		.upload-zone {
			padding: 26px 16px;
		}
		.upload-icon-container {
			width: 50px;
			height: 50px;
		}
		.upload-title {
			font-size: 14px;
		}
		.upload-subtitle {
			font-size: 12px;
		}
	}
</style>

