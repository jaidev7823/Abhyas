<script lang="ts">
	import { api } from '$lib/api';
	import type { ComparisonResponse, ReferenceData, ScoreData, SentenceSegment } from '$lib/types';
	import UploadZone from '$lib/components/UploadZone.svelte';
	import Timeline from '$lib/components/Timeline.svelte';
	import ScoreCard from '$lib/components/ScoreCard.svelte';

	let masterFile = $state<File | null>(null);
	let masterUrl = $state<string | null>(null);
	let reference = $state<ReferenceData | null>(null);
	let attemptReference = $state<ReferenceData | null>(null);
	let score = $state<ScoreData | null>(null);

	let loading = $state(false);
	let error = $state<string | null>(null);
	let step: 'upload' | 'analyzed' | 'done' = $state('upload');

	let audioEl = $state<HTMLAudioElement | null>(null);
	let isPlaying = $state(false);
	let currentTime = $state(0);
	let rafId = $state(0);
	let masterMuted = $state(false);
	let masterVolume = $state(0.75);
	let selectedSentenceIds = $state<number[]>([]);

	let isRecording = $state(false);
	let recordedBlob = $state<Blob | null>(null);
	let recordedUrl = $state<string | null>(null);
	let mediaRecorder = $state<MediaRecorder | null>(null);
	let recordingStopTimer = $state<number | null>(null);

	let isVideo = $state(false);
	let videoUrl = $state<string | null>(null);
	let videoEl = $state<HTMLVideoElement | null>(null);
	let previewRecordedUrl = $state<string | null>(null);
	let dubVideoEl = $state<HTMLVideoElement | null>(null);
	let dubAudioEl = $state<HTMLAudioElement | null>(null);
	let dubSyncId = $state(0);
	let dubPlaying = $state(false);
	let comparisonVideoEl = $state<HTMLVideoElement | null>(null);
	let comparisonMasterEl = $state<HTMLAudioElement | null>(null);
	let comparisonAttemptEl = $state<HTMLAudioElement | null>(null);
	let comparisonSyncId = $state(0);
	let comparisonCurrentTime = $state(0);
	let comparisonPlaying = $state(false);
	let attemptVolume = $state(0.9);
	let attemptMuted = $state(false);

	let sentences = $derived(reference?.sentences ?? []);
	let selectedSentences = $derived.by(() => {
		if (!reference || selectedSentenceIds.length === 0) return [];
		const selected = new Set(selectedSentenceIds);
		return sentences.filter((sentence) => selected.has(sentence.id));
	});
	let practiceRange = $derived.by(() => {
		if (!reference || selectedSentences.length === 0) {
			return { start: 0, end: reference?.duration ?? 0 };
		}
		return {
			start: Math.min(...selectedSentences.map((sentence) => sentence.start)),
			end: Math.max(...selectedSentences.map((sentence) => sentence.end)),
		};
	});
	let activeReference = $derived.by(() => {
		if (!reference) return null;
		return sliceReference(reference, practiceRange.start, practiceRange.end);
	});

	function getRecorderOptions(): MediaRecorderOptions {
		const preferredTypes = [
			'audio/webm;codecs=opus',
			'audio/ogg;codecs=opus',
			'audio/webm',
		];
		const mimeType = preferredTypes.find((type) => MediaRecorder.isTypeSupported(type));
		return {
			...(mimeType ? { mimeType } : {}),
			audioBitsPerSecond: 128000,
		};
	}

	function sliceReference(data: ReferenceData, start: number, end: number): ReferenceData {
		const duration = Math.max(0.1, end - start);
		const inRange = (time: number) => time >= start && time <= end;
		const frameIndexes = data.times
			.map((time, index) => ({ time, index }))
			.filter(({ time }) => inRange(time));
		const fallbackIndex = data.times.reduce((bestIndex, time, index) => {
			return Math.abs(time - start) < Math.abs(data.times[bestIndex] - start) ? index : bestIndex;
		}, 0);
		const indexes = frameIndexes.length > 0 ? frameIndexes.map(({ index }) => index) : [fallbackIndex];

		return {
			...data,
			words: data.words
				.filter((word) => word.end >= start && word.start <= end)
				.map((word) => ({
					...word,
					start: Math.max(0, word.start - start),
					end: Math.min(duration, word.end - start),
				})),
			sentences: data.sentences
				?.filter((sentence) => sentence.end >= start && sentence.start <= end)
				.map((sentence) => ({
					...sentence,
					start: Math.max(0, sentence.start - start),
					end: Math.min(duration, sentence.end - start),
				})),
			times: indexes.map((index) => Math.max(0, data.times[index] - start)),
			rms: indexes.map((index) => data.rms[index]),
			pitch: indexes.map((index) => data.pitch[index]),
			pause_mask: indexes.map((index) => data.pause_mask[index]),
			pause_regions: data.pause_regions
				.filter((region) => region.end >= start && region.start <= end)
				.map((region) => ({
					start: Math.max(0, region.start - start),
					end: Math.min(duration, region.end - start),
				})),
			cps: indexes.map((index) => data.cps[index]),
			duration,
		};
	}

	function clearAttempt() {
		stopComparison();
		recordedBlob = null;
		if (recordedUrl) URL.revokeObjectURL(recordedUrl);
		recordedUrl = null;
		score = null;
		attemptReference = null;
	}

	function setPracticeSelection(ids: number[]) {
		pause();
		selectedSentenceIds = [...new Set(ids)].sort((a, b) => a - b);
		clearAttempt();
		seek(0);
	}

	function selectSentence(id: number) {
		setPracticeSelection([id]);
	}

	function toggleSentence(sentence: SentenceSegment) {
		if (selectedSentenceIds.includes(sentence.id)) {
			setPracticeSelection(selectedSentenceIds.filter((id) => id !== sentence.id));
			return;
		}
		setPracticeSelection([...selectedSentenceIds, sentence.id]);
	}

	function onMasterFile(file: File) {
		if (masterUrl) URL.revokeObjectURL(masterUrl);
		if (videoUrl) URL.revokeObjectURL(videoUrl);
		if (previewRecordedUrl) URL.revokeObjectURL(previewRecordedUrl);
		masterFile = file;
		masterUrl = URL.createObjectURL(file);
		const videoTypes = ['video/mp4', 'video/webm', 'video/quicktime', 'video/x-msvideo', 'video/x-matroska'];
		isVideo = videoTypes.includes(file.type) || /\.(mp4|webm|mov|avi|mkv)$/i.test(file.name);
		videoUrl = isVideo ? URL.createObjectURL(file) : null;
		previewRecordedUrl = null;
		reference = null;
		attemptReference = null;
		score = null;
		recordedBlob = null;
		if (recordedUrl) URL.revokeObjectURL(recordedUrl);
		recordedUrl = null;
		step = 'upload';
		cleanupAudio();
	}

	function cleanupAudio() {
		if (audioEl) {
			audioEl.pause();
			audioEl.src = '';
		}
		if (videoEl) {
			videoEl.pause();
			videoEl.src = '';
		}
		if (dubVideoEl) {
			dubVideoEl.pause();
			dubVideoEl.src = '';
		}
		if (dubAudioEl) {
			dubAudioEl.pause();
			dubAudioEl.src = '';
		}
		if (comparisonVideoEl) {
			comparisonVideoEl.pause();
			comparisonVideoEl.src = '';
		}
		if (comparisonMasterEl) {
			comparisonMasterEl.pause();
			comparisonMasterEl.src = '';
		}
		if (comparisonAttemptEl) {
			comparisonAttemptEl.pause();
			comparisonAttemptEl.src = '';
		}
		if (rafId) cancelAnimationFrame(rafId);
		if (dubSyncId) { cancelAnimationFrame(dubSyncId); dubSyncId = 0; }
		if (comparisonSyncId) { cancelAnimationFrame(comparisonSyncId); comparisonSyncId = 0; }
		audioEl = null;
		videoEl = null;
		dubVideoEl = null;
		dubAudioEl = null;
		comparisonVideoEl = null;
		comparisonMasterEl = null;
		comparisonAttemptEl = null;
		isPlaying = false;
		comparisonPlaying = false;
		currentTime = 0;
		comparisonCurrentTime = 0;
	}

	function setupAudio(url: string) {
		cleanupAudio();
		const el = new Audio(url);
		el.preload = 'auto';
		el.volume = masterVolume;
		el.muted = masterMuted;
    el.onended = () => {
    	if (isRecording) {
    		stopRecording();
    	}
    
    	isPlaying = false;
    	currentTime = activeReference?.duration ?? 0;
    
    	if (rafId) {
    		cancelAnimationFrame(rafId);
    		rafId = 0;
    	}
    };
		audioEl = el;
	}

	function startPlaybackLoop() {
		if (rafId) cancelAnimationFrame(rafId);
		function tick() {
			if (audioEl) {
				if (audioEl.currentTime >= practiceRange.end) {
					pause();
					currentTime = activeReference?.duration ?? 0;
					return;
				}
				currentTime = Math.max(0, audioEl.currentTime - practiceRange.start);
				if (videoEl) {
					const videoTime = practiceRange.start + currentTime;
					if (Math.abs(videoEl.currentTime - videoTime) > 0.1) {
						videoEl.currentTime = videoTime;
					}
				}
			}
			if (audioEl && !audioEl.paused) rafId = requestAnimationFrame(tick);
		}
		rafId = requestAnimationFrame(tick);
	}

	async function play() {
		if (!audioEl) return;
		if (audioEl.currentTime < practiceRange.start || audioEl.currentTime >= practiceRange.end) {
			audioEl.currentTime = practiceRange.start;
			currentTime = 0;
			if (videoEl) videoEl.currentTime = practiceRange.start;
		}
		await audioEl.play();
		if (videoEl) {
			videoEl.currentTime = audioEl.currentTime;
			await videoEl.play().catch(() => {});
		}
		isPlaying = true;
		startPlaybackLoop();
	}

	function pause() {
		if (audioEl) audioEl.pause();
		if (videoEl) videoEl.pause();
		isPlaying = false;
		if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
	}

	function seek(t: number) {
		if (audioEl) {
			audioEl.currentTime = practiceRange.start + t;
			currentTime = t;
		}
		if (videoEl) {
			videoEl.currentTime = practiceRange.start + t;
		}
	}

	let recordingSyncId = $state(0);
	function startRecordingSync() {
		if (recordingSyncId) cancelAnimationFrame(recordingSyncId);
		function tick() {
			if (audioEl && videoEl && !audioEl.paused) {
				const videoTime = audioEl.currentTime;
				if (Math.abs(videoEl.currentTime - videoTime) > 0.1) {
					videoEl.currentTime = videoTime;
				}
			}
			if (audioEl && !audioEl.paused) recordingSyncId = requestAnimationFrame(tick);
		}
		recordingSyncId = requestAnimationFrame(tick);
	}
	function stopRecordingSync() {
		if (recordingSyncId) { cancelAnimationFrame(recordingSyncId); recordingSyncId = 0; }
	}

	function getDubDuration() {
		const fallback = activeReference?.duration ?? 0;
		const audioDuration = dubAudioEl?.duration;
		return Math.max(0, Math.min(fallback, Number.isFinite(audioDuration ?? NaN) ? audioDuration! : fallback));
	}

	function setDubPreviewTime(t: number) {
		if (!dubVideoEl || !dubAudioEl) return;
		const duration = getDubDuration();
		const nextTime = Math.max(0, Math.min(duration, t));
		dubAudioEl.currentTime = nextTime;
		dubVideoEl.currentTime = practiceRange.start + nextTime;
	}

	function startDubPreview(fromStart = false) {
		if (!dubVideoEl || !dubAudioEl) return;
		if (dubPlaying && !dubVideoEl.paused) return;
		const duration = getDubDuration();
		const existingTime = Math.max(0, dubAudioEl.currentTime || (dubVideoEl.currentTime - practiceRange.start));
		const startTime = fromStart || existingTime >= duration ? 0 : existingTime;
		setDubPreviewTime(startTime);
		dubVideoEl.play();
		dubAudioEl.play();
		if (dubSyncId) cancelAnimationFrame(dubSyncId);
		function tick() {
			if (dubVideoEl && dubAudioEl && !dubVideoEl.paused) {
				const attemptTime = Math.max(0, dubAudioEl.currentTime);
				const attemptDuration = getDubDuration();
				if (attemptTime >= attemptDuration) {
					stopDubPreview();
					setDubPreviewTime(attemptDuration);
					return;
				}
				const videoTime = practiceRange.start + attemptTime;
				if (Math.abs(videoTime - dubVideoEl.currentTime) > 0.12) {
					dubVideoEl.currentTime = videoTime;
				}
				dubSyncId = requestAnimationFrame(tick);
			}
		}
		dubSyncId = requestAnimationFrame(tick);
		dubPlaying = true;
	}
	function stopDubPreview() {
		if (dubSyncId) { cancelAnimationFrame(dubSyncId); dubSyncId = 0; }
		if (dubVideoEl) dubVideoEl.pause();
		if (dubAudioEl) dubAudioEl.pause();
		dubPlaying = false;
	}

	function toggleMasterMute() {
		masterMuted = !masterMuted;
		if (audioEl) audioEl.muted = masterMuted;
		if (comparisonMasterEl) comparisonMasterEl.muted = masterMuted;
	}

	function setMasterVolume(value: number) {
		masterVolume = Math.max(0, Math.min(1, value));
		if (audioEl) {
			audioEl.volume = masterVolume;
			if (masterVolume > 0 && masterMuted) {
				masterMuted = false;
				audioEl.muted = false;
			}
		}
		if (comparisonMasterEl) {
			comparisonMasterEl.volume = masterVolume;
			comparisonMasterEl.muted = masterMuted;
		}
	}

	function setAttemptVolume(value: number) {
		attemptVolume = Math.max(0, Math.min(1, value));
		if (comparisonAttemptEl) {
			comparisonAttemptEl.volume = attemptVolume;
			if (attemptVolume > 0 && attemptMuted) {
				attemptMuted = false;
				comparisonAttemptEl.muted = false;
			}
		}
	}

	function toggleAttemptMute() {
		attemptMuted = !attemptMuted;
		if (comparisonAttemptEl) comparisonAttemptEl.muted = attemptMuted;
	}

	function setComparisonTime(t: number) {
		const duration = getComparisonDuration();
		const nextTime = Math.max(0, Math.min(duration, t));
		comparisonCurrentTime = nextTime;
		if (comparisonVideoEl) comparisonVideoEl.currentTime = practiceRange.start + nextTime;
		if (comparisonMasterEl) comparisonMasterEl.currentTime = practiceRange.start + nextTime;
		if (comparisonAttemptEl) comparisonAttemptEl.currentTime = nextTime;
	}

	function getComparisonDuration() {
		const referenceDuration = activeReference?.duration ?? 0;
		const attemptDuration = comparisonAttemptEl?.duration;
		return Math.max(
			0,
			Math.min(referenceDuration, Number.isFinite(attemptDuration ?? NaN) ? attemptDuration! : referenceDuration)
		);
	}

	function startComparisonSync() {
		if (comparisonSyncId) cancelAnimationFrame(comparisonSyncId);
		function tick() {
			const duration = getComparisonDuration();
			const sourceTime = comparisonAttemptEl
				? comparisonAttemptEl.currentTime
				: comparisonVideoEl
					? comparisonVideoEl.currentTime - practiceRange.start
					: (comparisonMasterEl?.currentTime ?? practiceRange.start) - practiceRange.start;
			const t = Math.max(0, Math.min(duration, sourceTime));
			comparisonCurrentTime = t;

			if (comparisonMasterEl && Math.abs(comparisonMasterEl.currentTime - (practiceRange.start + t)) > 0.12) {
				comparisonMasterEl.currentTime = practiceRange.start + t;
			}
			if (comparisonAttemptEl && Math.abs(comparisonAttemptEl.currentTime - t) > 0.12) {
				comparisonAttemptEl.currentTime = t;
			}
			if (comparisonVideoEl && Math.abs(comparisonVideoEl.currentTime - (practiceRange.start + t)) > 0.12) {
				comparisonVideoEl.currentTime = practiceRange.start + t;
			}

			if (t >= duration) {
				stopComparison();
				comparisonCurrentTime = duration;
				return;
			}

			if (comparisonPlaying) comparisonSyncId = requestAnimationFrame(tick);
		}
		comparisonSyncId = requestAnimationFrame(tick);
	}

	async function playComparison() {
		if (!recordedUrl || !masterUrl || !activeReference) return;
		pause();
		stopDubPreview();
		const duration = getComparisonDuration();
		if (comparisonCurrentTime >= duration) comparisonCurrentTime = 0;
		setComparisonTime(comparisonCurrentTime);
		if (comparisonMasterEl) {
			comparisonMasterEl.volume = masterVolume;
			comparisonMasterEl.muted = masterMuted;
		}
		if (comparisonAttemptEl) {
			comparisonAttemptEl.volume = attemptVolume;
			comparisonAttemptEl.muted = attemptMuted;
		}
		comparisonPlaying = true;
		await Promise.all([
			comparisonVideoEl?.play().catch(() => undefined),
			comparisonMasterEl?.play().catch(() => undefined),
			comparisonAttemptEl?.play().catch(() => undefined),
		]);
		startComparisonSync();
	}

	function stopComparison() {
		if (comparisonSyncId) { cancelAnimationFrame(comparisonSyncId); comparisonSyncId = 0; }
		if (comparisonVideoEl) comparisonVideoEl.pause();
		if (comparisonMasterEl) comparisonMasterEl.pause();
		if (comparisonAttemptEl) comparisonAttemptEl.pause();
		comparisonPlaying = false;
	}

	async function analyze() {
		if (!masterFile) return;
		loading = true;
		error = null;
		try {
			const formData = new FormData();
			formData.append('audio', masterFile);
			const res = await api.post('/shadow/analyze-master', formData, {
				headers: { 'Content-Type': 'multipart/form-data' },
				timeout: 120000,
			});
			reference = res.data;
			selectedSentenceIds = res.data.sentences?.[0] ? [res.data.sentences[0].id] : [];
			attemptReference = null;
			step = 'analyzed';
			setupAudio(masterUrl!);
			currentTime = 0;
		} catch (e: any) {
			error = e?.response?.data?.detail || e?.message || 'Analysis failed';
		} finally {
			loading = false;
		}
	}
// Add these new state variables at the top of your state declarations
    let audioDevices = $state<MediaDeviceInfo[]>([]);
    let selectedDeviceId = $state<string>('');

    // Call this when the component mounts or when step === 'upload' finishes
    async function loadMicrophones() {
        try {
            // We request generic permission first, otherwise device labels will be blank strings
            await navigator.mediaDevices.getUserMedia({ audio: true });
            const devices = await navigator.mediaDevices.enumerateDevices();
            audioDevices = devices.filter(device => device.kind === 'audioinput');
            
            // Default to the first one if nothing is selected yet
            if (audioDevices.length > 0 && !selectedDeviceId) {
                selectedDeviceId = audioDevices[0].deviceId;
            }
        } catch (e) {
            console.error('Failed to list microphones:', e);
        }
    }

    // Run this reactively when the user reaches the recording stage
    $effect(() => {
        if (reference) {
            loadMicrophones();
        }
    });
async function startRecording() {
        if (!activeReference) return;
        let stream: MediaStream | null = null;
        let recorder: MediaRecorder | null = null;
        try {
            if (recordedUrl) URL.revokeObjectURL(recordedUrl);
            recordedBlob = null;
            recordedUrl = null;
            score = null;
            attemptReference = null;

            stream = await navigator.mediaDevices.getUserMedia({
                audio: {
                    // CRITICAL CHANGE: Force the browser to use the chosen device
                    deviceId: selectedDeviceId ? { exact: selectedDeviceId } : undefined,
                    echoCancellation: false,
                    noiseSuppression: false,
                    autoGainControl: false,
                    channelCount: 1,
                    sampleRate: 48000,
                },
            });
			const recorderOptions = getRecorderOptions();
			recorder = new MediaRecorder(stream, recorderOptions);
			const activeStream = stream;
			const activeRecorder = recorder;
			const chunks: BlobPart[] = [];
			recorder.ondataavailable = (e) => {
				if (e.data.size > 0) chunks.push(e.data);
			};
			recorder.onstop = () => {
				const blob = new Blob(chunks, { type: activeRecorder.mimeType || recorderOptions.mimeType || 'audio/webm' });
				recordedBlob = blob;
				if (recordedUrl) URL.revokeObjectURL(recordedUrl);
				recordedUrl = URL.createObjectURL(blob);
				activeStream.getTracks().forEach((t) => t.stop());
				if (recordingStopTimer) {
					clearTimeout(recordingStopTimer);
					recordingStopTimer = null;
				}
				isRecording = false;
			};
			mediaRecorder = recorder;
			isRecording = true;
			seek(0);
			recorder.start();
			await play();
			if (videoEl) {
				videoEl.currentTime = practiceRange.start;
				videoEl.muted = true;
				await videoEl.play().catch(() => {});
				startRecordingSync();
			}
      recordingStopTimer = window.setTimeout(() => {
      	if (
      		activeRecorder.state === 'recording' &&
      		audioEl &&
      		!audioEl.ended
      	) {
      		stopRecording();
      	}
      }, (activeReference.duration + 1) * 1000);
		} catch (e: any) {
			isRecording = false;
			pause();
			error = e?.name === 'NotAllowedError' ? 'Microphone access denied' : e?.message || 'Recording failed';
			if (recorder?.state === 'recording') recorder.stop();
			stream?.getTracks().forEach((t) => t.stop());
		}
	}

	function stopRecording() {
		if (mediaRecorder && mediaRecorder.state === 'recording') {
			mediaRecorder.stop();
		}
		stopRecordingSync();
		pause();
		isRecording = false;
	}

	async function compare() {
		if (!masterFile || !recordedBlob || !activeReference) return;
		loading = true;
		error = null;
		try {
			const formData = new FormData();
			formData.append('master_audio', masterFile);
			formData.append('master_start', String(practiceRange.start));
			formData.append('master_end', String(practiceRange.end));
			const ext = recordedBlob.type.includes('ogg') ? 'ogg' : 'webm';
			formData.append('user_audio', recordedBlob, `recording.${ext}`);
			const res = await api.post('/shadow/compare-attempt', formData, {
				headers: { 'Content-Type': 'multipart/form-data' },
				timeout: 120000,
			});
			const data = res.data as ComparisonResponse;
			score = {
				overall: data.overall,
				timing: data.timing,
				pitch: data.pitch,
				rhythm: data.rhythm,
				pacing: data.pacing,
			};
			attemptReference = data.attempt ?? null;
			comparisonCurrentTime = 0;
			step = 'done';
		} catch (e: any) {
			error = e?.response?.data?.detail || e?.message || 'Comparison failed';
		} finally {
			loading = false;
		}
	}

	function resetAll() {
		if (mediaRecorder && mediaRecorder.state === 'recording') mediaRecorder.stop();
		if (masterUrl) URL.revokeObjectURL(masterUrl);
		if (videoUrl) URL.revokeObjectURL(videoUrl);
		if (recordedUrl) URL.revokeObjectURL(recordedUrl);
		if (previewRecordedUrl) URL.revokeObjectURL(previewRecordedUrl);
		stopDubPreview();
		stopComparison();
		stopRecordingSync();
		cleanupAudio();
		masterFile = null;
		masterUrl = null;
		videoUrl = null;
		isVideo = false;
		previewRecordedUrl = null;
		dubVideoEl = null;
		dubAudioEl = null;
		reference = null;
		attemptReference = null;
		score = null;
		recordedBlob = null;
		recordedUrl = null;
		error = null;
		step = 'upload';
	}
</script>

<div class="app">
	<header class="header">
		<h1 class="title">shadowing coach</h1>
		<p class="subtitle">speak with precision</p>
	</header>

	<main class="main">
		{#if error}
			<div class="error-banner">
				<span>{error}</span>
				<button class="dismiss" onclick={() => error = null}>×</button>
			</div>
		{/if}

		<!-- Step 1: Upload -->
		<section class="section">
			<h2 class="section-label">
				<span class="step-num">1</span>
				{isVideo ? 'Upload Master Video' : 'Upload Master Audio'}
			</h2>
			{#if !masterFile}
				<UploadZone onFile={onMasterFile} />
			{:else}
				<div class="file-selected">
					<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#4fc3f7" stroke-width="2">
						<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
						<polyline points="14 2 14 8 20 8" />
					</svg>
					<span class="file-name">{masterFile.name}</span>
					<span class="file-size">({(masterFile.size / 1024).toFixed(0)} KB)</span>
					<button class="link-btn" onclick={resetAll}>Change</button>
				</div>
				<div class="analyze-row">
					<button class="btn btn-primary" onclick={analyze} disabled={loading}>
						{#if loading}
              <span class="spinner"></span>
              Analyzing...
						{:else}
							Analyze Audio
						{/if}
					</button>
				</div>
			{/if}
		</section>

		<!-- Step 2: Blueprint + Playback -->
		{#if reference && activeReference}
			<section class="section">
				<h2 class="section-label">
					<span class="step-num">2</span>
					Speaking Blueprint
				</h2>
				{#if sentences.length > 0}
					<div class="practice-picker">
						<div class="picker-row">
							<label class="picker-label" for="sentence-select">Practice sentence</label>
							<select
								id="sentence-select"
								class="sentence-select"
								value={selectedSentenceIds[0] ?? ''}
								onchange={(e) => selectSentence(Number((e.currentTarget as HTMLSelectElement).value))}
							>
								{#each sentences as sentence}
									<option value={sentence.id}>
										{sentence.index + 1}. {sentence.text}
									</option>
								{/each}
							</select>
						</div>
						<div class="sentence-checklist" aria-label="Select multiple sentences">
							{#each sentences as sentence}
								<label class="sentence-chip" class:checked={selectedSentenceIds.includes(sentence.id)}>
									<input
										type="checkbox"
										checked={selectedSentenceIds.includes(sentence.id)}
										onchange={() => toggleSentence(sentence)}
									/>
									<span>{sentence.index + 1}</span>
								</label>
							{/each}
						</div>
						<p class="hint">
							Practicing {selectedSentences.length || sentences.length} sentence{(selectedSentences.length || sentences.length) === 1 ? '' : 's'}
							({practiceRange.start.toFixed(1)}s-{practiceRange.end.toFixed(1)}s)
						</p>
					</div>
				{/if}
			<Timeline
				reference={activeReference}
				comparisonReference={attemptReference}
				{currentTime}
				{isPlaying}
				{masterMuted}
				{masterVolume}
				onPlay={play}
				onPause={pause}
				onSeek={seek}
				onToggleMute={toggleMasterMute}
				onVolumeChange={setMasterVolume}
			/>
			{#if isVideo && videoUrl}
				<div class="video-preview-container">
					<video
						class="video-preview"
						src={videoUrl}
						playsinline
						muted
						bind:this={videoEl}
					></video>
				</div>
			{/if}
		</section>

			<!-- Step 3: Recording -->
			<section class="section">
				<h2 class="section-label">
					<span class="step-num">3</span>
					Record Your Attempt
				</h2>
				<div class="recording-area">
				<!-- NEW MIC SELECTOR DROPDOWN -->
                    {#if audioDevices.length > 1 && !isRecording && !recordedBlob}
                        <div class="mic-selector-row">
                            <label for="mic-select" class="picker-label">Microphone</label>
                            <select 
                                id="mic-select" 
                                class="sentence-select" 
                                bind:value={selectedDeviceId}
                            >
                                {#each audioDevices as device, i}
                                    <option value={device.deviceId}>
                                        {device.label || `Microphone ${i + 1}`}
                                    </option>
                                {/each}
                            </select>
                        </div>
                    {/if}

					{#if !recordedBlob && !isRecording}
						<button class="btn btn-record" onclick={startRecording}>
							<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
								<circle cx="12" cy="12" r="8" />
							</svg>
							Start Recording
						</button>
						<p class="hint">Max {activeReference.duration.toFixed(0)} seconds</p>
					{/if}

					{#if isRecording}
						<div class="recording-active">
              <div class="rec-pulse"></div>
              <span class="rec-text">Recording...</span>
							<button class="btn btn-secondary" onclick={stopRecording}>
								Stop
							</button>
						</div>
					{/if}

				{#if recordedUrl && !isRecording}
					<div class="recorded-preview">
						{#if isVideo && videoUrl}
							<div class="dub-preview-container">
								<video
									class="dub-preview-video"
									src={videoUrl}
									playsinline
									controls
									muted
									bind:this={dubVideoEl}
									onplay={() => {
										if (dubAudioEl) {
											dubAudioEl.currentTime = Math.max(0, (dubVideoEl?.currentTime ?? practiceRange.start) - practiceRange.start);
											dubAudioEl.play();
											startDubPreview();
										}
									}}
									onpause={() => stopDubPreview()}
									onended={() => stopDubPreview()}
									onseeked={() => {
										if (dubAudioEl && dubVideoEl) {
											dubAudioEl.currentTime = Math.max(0, dubVideoEl.currentTime - practiceRange.start);
										}
									}}
								></video>
								<div class="dub-preview-overlay">
									<span class="dub-label">Your Dub + Original Video</span>
								</div>
							</div>
						{/if}
            <audio
							controls
							src={recordedUrl}
							class="audio-player"
							bind:this={dubAudioEl}
							onplay={() => {
								if (isVideo && videoUrl) startDubPreview();
							}}
							onpause={() => {
								if (isVideo && videoUrl) stopDubPreview();
							}}
							onseeked={() => {
								if (isVideo && videoUrl) setDubPreviewTime(dubAudioEl?.currentTime ?? 0);
							}}
						></audio>
						<div class="compare-row">
							{#if isVideo && videoUrl}
								<button class="btn btn-secondary" onclick={dubPlaying ? stopDubPreview : () => startDubPreview()}>
									{dubPlaying ? 'Pause Dub Preview' : 'Play Dub Preview'}
								</button>
							{/if}
							<button class="btn btn-primary" onclick={compare} disabled={loading}>
								{#if loading}
                  <span class="spinner"></span>
                  Comparing...
								{:else}
									Compare with Master
								{/if}
							</button>
							<button class="btn btn-secondary" onclick={() => {
								stopDubPreview();
								stopComparison();
								recordedBlob = null;
								if (recordedUrl) URL.revokeObjectURL(recordedUrl);
								recordedUrl = null;
								score = null;
								attemptReference = null;
							}}>Re-record</button>
						</div>
					</div>
				{/if}
				</div>
			</section>
		{/if}

		<!-- Step 4: Score -->
		{#if score && recordedUrl && activeReference}
			<section class="section">
				<h2 class="section-label">
					<span class="step-num">4</span>
					Compare Playback
				</h2>
				<div class="comparison-player">
					{#if isVideo && videoUrl}
						<video
							class="comparison-video"
							src={videoUrl}
							playsinline
							muted
							bind:this={comparisonVideoEl}
							onseeked={() => setComparisonTime(Math.max(0, (comparisonVideoEl?.currentTime ?? practiceRange.start) - practiceRange.start))}
						></video>
					{:else}
						<div class="comparison-audio-only">
							<span>Audio comparison</span>
						</div>
					{/if}

					<audio src={masterUrl ?? ''} bind:this={comparisonMasterEl}></audio>
					<audio src={recordedUrl} bind:this={comparisonAttemptEl}></audio>

					<div class="comparison-controls">
						<button class="btn btn-primary" onclick={comparisonPlaying ? stopComparison : playComparison}>
							{comparisonPlaying ? 'Pause' : 'Play Comparison'}
						</button>
						<input
							class="comparison-scrubber"
							type="range"
							min="0"
							max={getComparisonDuration()}
							step="0.05"
							value={comparisonCurrentTime}
							oninput={(e) => setComparisonTime(Number((e.currentTarget as HTMLInputElement).value))}
						/>
						<span class="comparison-time">
							{comparisonCurrentTime.toFixed(1)}s / {getComparisonDuration().toFixed(1)}s
						</span>
					</div>

					<div class="track-mixer">
						<div class="track-control master-track">
							<div class="track-label">
								<span class="track-dot"></span>
								<span>Master</span>
							</div>
							<button class="mini-btn" onclick={toggleMasterMute}>{masterMuted ? 'Unmute' : 'Mute'}</button>
							<input type="range" min="0" max="1" step="0.05" value={masterVolume} oninput={(e) => setMasterVolume(Number((e.currentTarget as HTMLInputElement).value))} />
						</div>
						<div class="track-control attempt-track">
							<div class="track-label">
								<span class="track-dot"></span>
								<span>Your voice</span>
							</div>
							<button class="mini-btn" onclick={toggleAttemptMute}>{attemptMuted ? 'Unmute' : 'Mute'}</button>
							<input type="range" min="0" max="1" step="0.05" value={attemptVolume} oninput={(e) => setAttemptVolume(Number((e.currentTarget as HTMLInputElement).value))} />
						</div>
					</div>
				</div>

				<ScoreCard {score} />
				<div class="reset-row">
					<button class="btn btn-secondary" onclick={resetAll}>Start Over</button>
				</div>
			</section>
		{/if}
	</main>
</div>

<style>
.mic-selector-row {
        display: grid;
        grid-template-columns: 140px 1fr;
        gap: 12px;
        align-items: center;
        margin-bottom: 16px;
    }
	.app {
		max-width: 1000px;
		margin: 0 auto;
		padding: 32px 20px 64px;
		font-family: 'SF Pro Display', -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif;
	}

	.header {
		text-align: center;
		margin-bottom: 32px;
	}

	.title {
		font-size: 24px;
		font-weight: 700;
		color: #fff;
		margin: 0;
		letter-spacing: 1px;
		text-transform: uppercase;
	}

	.subtitle {
		font-size: 13px;
		color: #666;
		margin: 4px 0 0;
		letter-spacing: 2px;
		text-transform: uppercase;
	}

	.main {
		display: flex;
		flex-direction: column;
		gap: 24px;
	}

	.section {
		background: #181818;
		border-radius: 14px;
		padding: 20px 24px;
		border: 1px solid #222;
	}

	.section-label {
		display: flex;
		align-items: center;
		gap: 10px;
		font-size: 14px;
		font-weight: 600;
		color: #ccc;
		margin: 0 0 16px;
		text-transform: uppercase;
		letter-spacing: 0.5px;
	}

	.step-num {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 22px;
		height: 22px;
		border-radius: 50%;
		background: #333;
		color: #888;
		font-size: 11px;
		font-weight: 700;
		flex-shrink: 0;
	}

	.file-selected {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 12px 16px;
		background: #1f1f1f;
		border-radius: 8px;
		margin-bottom: 12px;
	}

	.file-name {
		color: #ccc;
		font-size: 14px;
		font-weight: 500;
	}

	.file-size {
		color: #666;
		font-size: 12px;
	}

	.link-btn {
		background: none;
		border: none;
		color: #4fc3f7;
		cursor: pointer;
		font-size: 13px;
		margin-left: auto;
		padding: 4px 8px;
	}

	.link-btn:hover {
		text-decoration: underline;
	}

	.analyze-row {
		display: flex;
		gap: 12px;
	}

	.practice-picker {
		display: flex;
		flex-direction: column;
		gap: 10px;
		margin-bottom: 16px;
		padding: 12px;
		background: #1f1f1f;
		border: 1px solid #2a2a2a;
		border-radius: 8px;
	}

	.picker-row {
		display: grid;
		grid-template-columns: 140px 1fr;
		gap: 12px;
		align-items: center;
	}

	.picker-label {
		color: #888;
		font-size: 12px;
		font-weight: 600;
		text-transform: uppercase;
		letter-spacing: 0.5px;
	}

	.sentence-select {
		width: 100%;
		min-width: 0;
		background: #151515;
		border: 1px solid #3a3a3a;
		border-radius: 7px;
		color: #ddd;
		font-size: 13px;
		padding: 8px 10px;
	}

	.sentence-checklist {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}

	.sentence-chip {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		min-width: 38px;
		height: 30px;
		justify-content: center;
		background: #151515;
		border: 1px solid #3a3a3a;
		border-radius: 7px;
		color: #888;
		cursor: pointer;
		font-size: 12px;
		font-weight: 600;
		padding: 0 8px;
	}

	.sentence-chip.checked {
		border-color: #4fc3f7;
		color: #e0e0e0;
		background: rgba(79, 195, 247, 0.12);
	}

	.sentence-chip input {
		margin: 0;
		accent-color: #4fc3f7;
	}

	.btn {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		padding: 10px 20px;
		border-radius: 8px;
		border: none;
		font-size: 14px;
		font-weight: 500;
		cursor: pointer;
		transition: all 0.15s;
	}

	.btn:disabled {
		opacity: 0.5;
		cursor: not-allowed;
	}

	.btn-primary {
		background: #4fc3f7;
		color: #000;
	}

	.btn-primary:hover:not(:disabled) {
		background: #39b0e4;
	}

	.btn-secondary {
		background: #2a2a2a;
		color: #ccc;
		border: 1px solid #444;
	}

	.btn-secondary:hover:not(:disabled) {
		background: #333;
		border-color: #555;
	}

	.btn-record {
		background: #f44336;
		color: #fff;
	}

	.btn-record:hover {
		background: #d32f2f;
	}

	.hint {
		color: #666;
		font-size: 12px;
		margin: 8px 0 0;
	}

	.recording-area {
		padding: 4px 0;
	}

	.recording-active {
		display: flex;
		align-items: center;
		gap: 12px;
		padding: 12px 16px;
		background: rgba(244, 67, 54, 0.1);
		border-radius: 8px;
		border: 1px solid rgba(244, 67, 54, 0.3);
	}

	.rec-pulse {
		width: 12px;
		height: 12px;
		border-radius: 50%;
		background: #f44336;
		animation: pulse 1s ease-in-out infinite;
		flex-shrink: 0;
	}

	@keyframes pulse {
		0%, 100% { opacity: 1; transform: scale(1); }
		50% { opacity: 0.5; transform: scale(0.8); }
	}

	.rec-text {
		color: #f44336;
		font-size: 14px;
		font-weight: 500;
	}

	.recorded-preview {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}

	.audio-player {
		width: 100%;
		height: 40px;
		border-radius: 6px;
	}

	.compare-row {
		display: flex;
		gap: 12px;
	}

	.reset-row {
		margin-top: 16px;
		display: flex;
		justify-content: center;
	}

	.spinner {
		width: 14px;
		height: 14px;
		border: 2px solid rgba(0,0,0,0.2);
		border-top-color: #000;
		border-radius: 50%;
		animation: spin 0.6s linear infinite;
	}

	@keyframes spin {
		to { transform: rotate(360deg); }
	}

	.error-banner {
		display: flex;
		align-items: center;
		gap: 12px;
		padding: 10px 16px;
		background: rgba(244,67,54,0.1);
		border: 1px solid rgba(244,67,54,0.3);
		border-radius: 8px;
		color: #f44336;
		font-size: 13px;
	}

	.dismiss {
		background: none;
		border: none;
		color: #f44336;
		cursor: pointer;
		font-size: 18px;
		margin-left: auto;
		padding: 0 4px;
	}

	.video-preview-container {
		margin-top: 16px;
		border-radius: 8px;
		overflow: hidden;
		border: 1px solid #333;
		background: #000;
	}

	.video-preview {
		width: 100%;
		max-height: 360px;
		display: block;
		object-fit: contain;
		background: #000;
	}

	.dub-preview-container {
		position: relative;
		border-radius: 8px;
		overflow: hidden;
		border: 1px solid #4fc3f7;
		background: #000;
	}

	.dub-preview-video {
		width: 100%;
		max-height: 360px;
		display: block;
		object-fit: contain;
		background: #000;
	}

	.dub-preview-overlay {
		position: absolute;
		top: 8px;
		left: 8px;
		background: rgba(0, 0, 0, 0.7);
		border: 1px solid rgba(79, 195, 247, 0.4);
		border-radius: 6px;
		padding: 4px 10px;
	}

	.dub-label {
		color: #4fc3f7;
		font-size: 11px;
		font-weight: 600;
		text-transform: uppercase;
		letter-spacing: 0.5px;
	}

	.comparison-player {
		display: flex;
		flex-direction: column;
		gap: 14px;
		margin-bottom: 18px;
		padding: 14px;
		background: #111;
		border: 1px solid #2d2d2d;
		border-radius: 8px;
	}

	.comparison-video,
	.comparison-audio-only {
		width: 100%;
		max-height: 420px;
		border-radius: 8px;
		background: #000;
		border: 1px solid #333;
	}

	.comparison-video {
		display: block;
		object-fit: contain;
	}

	.comparison-audio-only {
		min-height: 120px;
		display: flex;
		align-items: center;
		justify-content: center;
		color: #888;
		font-size: 13px;
		text-transform: uppercase;
		letter-spacing: 0.5px;
	}

	.comparison-controls {
		display: grid;
		grid-template-columns: auto minmax(120px, 1fr) auto;
		gap: 12px;
		align-items: center;
	}

	.comparison-scrubber {
		width: 100%;
		accent-color: #4fc3f7;
	}

	.comparison-time {
		color: #888;
		font-size: 12px;
		font-family: monospace;
		white-space: nowrap;
	}

	.track-mixer {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 12px;
	}

	.track-control {
		display: grid;
		grid-template-columns: minmax(92px, auto) auto minmax(110px, 1fr);
		gap: 10px;
		align-items: center;
		padding: 10px 12px;
		background: #191919;
		border: 1px solid #303030;
		border-radius: 8px;
	}

	.track-label {
		display: flex;
		align-items: center;
		gap: 8px;
		color: #ddd;
		font-size: 13px;
		font-weight: 600;
	}

	.track-dot {
		width: 9px;
		height: 9px;
		border-radius: 50%;
		background: #4fc3f7;
	}

	.attempt-track .track-dot {
		background: #ffb74d;
	}

	.track-control input {
		width: 100%;
		accent-color: #4fc3f7;
	}

	.attempt-track input {
		accent-color: #ffb74d;
	}

	.mini-btn {
		height: 30px;
		padding: 0 10px;
		background: #252525;
		border: 1px solid #444;
		border-radius: 6px;
		color: #ccc;
		font-size: 12px;
		cursor: pointer;
	}

	.mini-btn:hover {
		border-color: #666;
		color: #fff;
	}

	@media (max-width: 720px) {
		.comparison-controls,
		.track-mixer,
		.track-control,
		.picker-row,
		.mic-selector-row {
			grid-template-columns: 1fr;
		}

		.compare-row {
			flex-direction: column;
			align-items: stretch;
		}
	}
</style>
