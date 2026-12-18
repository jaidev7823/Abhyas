<script lang="ts">
	import { api } from '$lib/api';
	import type { ComparisonResponse, ReferenceData, ScoreData, SentenceSegment } from '$lib/types';
	import UploadZone from '$lib/components/UploadZone.svelte';
	import Timeline from '$lib/components/Timeline.svelte';
	import ScoreCard from '$lib/components/ScoreCard.svelte';

	// --- State ---
	let masterFile = $state<File | null>(null);
	let masterUrl = $state<string | null>(null);
	let reference = $state<ReferenceData | null>(null);
	let attemptReference = $state<ReferenceData | null>(null);
	let score = $state<ScoreData | null>(null);
	let showScoreModal = $state(false);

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
	let attemptAudioEl = $state<HTMLAudioElement | null>(null);
	let attemptVolume = $state(0.9);
	let attemptMuted = $state(false);
	let liveMicLevel = $state(0);
	let liveMeterData = $state<number[]>(Array(18).fill(0));
	let liveMeterRaf = $state(0);
	let liveAudioContext = $state<AudioContext | null>(null);

	let audioDevices = $state<MediaDeviceInfo[]>([]);
	let selectedDeviceId = $state<string>('');

	// --- Derived Practice Slicing ---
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

	let isAllSelected = $derived(
		sentences.length > 0 && selectedSentenceIds.length === sentences.length
	);

	// Karaoke Subtitle Derived Words
	let currentSentenceWords = $derived.by(() => {
		if (!activeReference || !activeReference.words) return [];
		const currentSent = activeReference.sentences?.find(
			(s) => currentTime >= s.start && currentTime <= s.end
		);
		if (currentSent) {
			const words = activeReference.words.filter(
				(w) => w.start >= currentSent.start - 0.05 && w.end <= currentSent.end + 0.05
			);
			if (words.length > 0) return words;
		}
		if (activeReference.words.length <= 16) {
			return activeReference.words;
		}
		const activeIdx = activeReference.words.findIndex(
			(w) => currentTime >= w.start && currentTime <= w.end
		);
		if (activeIdx !== -1) {
			const startIdx = Math.max(0, activeIdx - 3);
			const endIdx = Math.min(activeReference.words.length, activeIdx + 5);
			return activeReference.words.slice(startIdx, endIdx);
		}
		return activeReference.words.slice(0, 10);
	});

	let activeSentenceText = $derived.by(() => {
		if (!activeReference) return '';
		const currentAbsoluteTime = practiceRange.start + currentTime;
		return (
			sentences.find((s) => currentAbsoluteTime >= s.start && currentAbsoluteTime <= s.end)?.text ??
			selectedSentences[0]?.text ??
			''
		);
	});

	// --- Helper Functions ---
	function formatTimecode(sec: number): string {
		const mins = Math.floor(sec / 60);
		const secs = Math.floor(sec % 60);
		const tenths = Math.floor((sec % 1) * 10);
		return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}.${tenths}`;
	}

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
		pause();
		stopAttemptAudioPlayback();
		attemptAudioBuffer = null;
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
			if (selectedSentenceIds.length > 1) {
				setPracticeSelection(selectedSentenceIds.filter((id) => id !== sentence.id));
			}
			return;
		}
		setPracticeSelection([...selectedSentenceIds, sentence.id]);
	}

	function toggleSelectAll() {
		if (isAllSelected) {
			if (sentences.length > 0) {
				setPracticeSelection([sentences[0].id]);
			}
		} else {
			setPracticeSelection(sentences.map((s) => s.id));
		}
	}

	function onMasterFile(file: File) {
		if (masterUrl) URL.revokeObjectURL(masterUrl);
		if (videoUrl) URL.revokeObjectURL(videoUrl);
		masterFile = file;
		masterUrl = URL.createObjectURL(file);
		const videoTypes = ['video/mp4', 'video/webm', 'video/quicktime', 'video/x-msvideo', 'video/x-matroska'];
		isVideo = videoTypes.includes(file.type) || /\.(mp4|webm|mov|avi|mkv)$/i.test(file.name);
		videoUrl = isVideo ? URL.createObjectURL(file) : null;
		reference = null;
		attemptReference = null;
		score = null;
		recordedBlob = null;
		if (recordedUrl) URL.revokeObjectURL(recordedUrl);
		recordedUrl = null;
		step = 'upload';
		cleanupAudio();
	}

	// --- Attempt Web Audio Engine for Sample-Accurate Sync ---
	let attemptAudioContext: AudioContext | null = null;
	let attemptAudioBuffer = $state<AudioBuffer | null>(null);
	let attemptSourceNode: AudioBufferSourceNode | null = null;
	let attemptGainNode: GainNode | null = null;

	function getAttemptAudioContext(): AudioContext {
		if (!attemptAudioContext || attemptAudioContext.state === 'closed') {
			const AudioContextCtor = window.AudioContext || (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
			attemptAudioContext = new AudioContextCtor();
		}
		if (attemptAudioContext.state === 'suspended') {
			attemptAudioContext.resume().catch(() => {});
		}
		return attemptAudioContext;
	}

	function stopAttemptAudioPlayback() {
		if (attemptSourceNode) {
			try {
				attemptSourceNode.onended = null;
				attemptSourceNode.stop();
				attemptSourceNode.disconnect();
			} catch (_) {}
			attemptSourceNode = null;
		}
	}

	function startAttemptAudioPlayback(offset: number) {
		stopAttemptAudioPlayback();
		if (!attemptAudioBuffer || !recordedUrl) return;
		const ctx = getAttemptAudioContext();
		if (!attemptGainNode) {
			attemptGainNode = ctx.createGain();
			attemptGainNode.connect(ctx.destination);
		}
		attemptGainNode.gain.value = attemptMuted ? 0 : attemptVolume;

		if (offset < attemptAudioBuffer.duration) {
			const source = ctx.createBufferSource();
			source.buffer = attemptAudioBuffer;
			source.connect(attemptGainNode);
			const safeOffset = Math.max(0, Math.min(attemptAudioBuffer.duration - 0.001, offset));
			source.start(0, safeOffset);
			attemptSourceNode = source;
		}
	}

	function cleanupAudio() {
		stopAttemptAudioPlayback();
		if (attemptAudioContext) {
			attemptAudioContext.close().catch(() => {});
			attemptAudioContext = null;
			attemptGainNode = null;
		}
		attemptAudioBuffer = null;
		if (audioEl) {
			audioEl.pause();
			audioEl.src = '';
		}
		if (videoEl) {
			videoEl.pause();
			videoEl.src = '';
		}
		if (attemptAudioEl) {
			attemptAudioEl.pause();
			attemptAudioEl.src = '';
		}
		if (rafId) cancelAnimationFrame(rafId);
		audioEl = null;
		videoEl = null;
		attemptAudioEl = null;
		isPlaying = false;
		currentTime = 0;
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
			currentTime = getPlaybackDuration();
			if (rafId) {
				cancelAnimationFrame(rafId);
				rafId = 0;
			}
		};
		audioEl = el;
	}

	function getAttemptDuration() {
		if (attemptAudioBuffer) return attemptAudioBuffer.duration;
		const mediaDuration = attemptAudioEl?.duration;
		if (Number.isFinite(mediaDuration ?? NaN)) return mediaDuration!;
		return attemptReference?.duration ?? activeReference?.duration ?? 0;
	}

	function getPlaybackDuration() {
		const referenceDuration = activeReference?.duration ?? 0;
		if (!recordedUrl) return referenceDuration;
		return Math.max(0, Math.min(referenceDuration, getAttemptDuration() || referenceDuration));
	}

	function startPlaybackLoop() {
		if (rafId) cancelAnimationFrame(rafId);
		function tick() {
			if (audioEl) {
				const duration = getPlaybackDuration();
				const nextTime = Math.max(0, audioEl.currentTime - practiceRange.start);
				if (nextTime >= duration || audioEl.currentTime >= practiceRange.start + duration) {
					pause();
					seek(duration);
					if (isRecording) stopRecording();
					return;
				}
				currentTime = nextTime;
				if (videoEl) {
					const videoTime = practiceRange.start + currentTime;
					if (Math.abs(videoEl.currentTime - videoTime) > 0.1) {
						videoEl.currentTime = videoTime;
					}
				}
				if (attemptAudioEl && !attemptAudioBuffer && recordedUrl && Math.abs(attemptAudioEl.currentTime - currentTime) > 0.12) {
					attemptAudioEl.currentTime = currentTime;
				}
			}
			if (audioEl && !audioEl.paused) rafId = requestAnimationFrame(tick);
		}
		rafId = requestAnimationFrame(tick);
	}

	async function play() {
		if (!audioEl) return;
		const duration = getPlaybackDuration();
		if (currentTime >= duration || audioEl.currentTime < practiceRange.start || audioEl.currentTime >= practiceRange.start + duration) {
			seek(0);
		}
		audioEl.volume = masterVolume;
		audioEl.muted = masterMuted;

		if (recordedUrl && attemptAudioBuffer) {
			const ctx = getAttemptAudioContext();
			if (ctx.state === 'suspended') {
				await ctx.resume().catch(() => {});
			}
			startAttemptAudioPlayback(currentTime);
		} else if (attemptAudioEl && recordedUrl) {
			attemptAudioEl.volume = attemptVolume;
			attemptAudioEl.muted = attemptMuted || !recordedUrl;
			attemptAudioEl.currentTime = currentTime;
			await attemptAudioEl.play().catch(() => {});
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
		stopAttemptAudioPlayback();
		if (attemptAudioEl) attemptAudioEl.pause();
		isPlaying = false;
		if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
	}

	function seek(t: number) {
		const duration = getPlaybackDuration();
		const nextTime = Math.max(0, Math.min(duration, t));
		currentTime = nextTime;
		if (audioEl) {
			audioEl.currentTime = practiceRange.start + nextTime;
		}
		if (videoEl) {
			videoEl.currentTime = practiceRange.start + nextTime;
		}
		if (attemptAudioEl) {
			try {
				attemptAudioEl.currentTime = nextTime;
			} catch (_) {}
		}
		if (isPlaying && attemptAudioBuffer && recordedUrl) {
			startAttemptAudioPlayback(nextTime);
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

	function toggleMasterMute() {
		masterMuted = !masterMuted;
		if (audioEl) audioEl.muted = masterMuted;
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
	}

	function setAttemptVolume(value: number) {
		attemptVolume = Math.max(0, Math.min(1, value));
		if (attemptGainNode) {
			attemptGainNode.gain.value = attemptMuted ? 0 : attemptVolume;
		}
		if (attemptVolume > 0 && attemptMuted) {
			attemptMuted = false;
			if (attemptGainNode) attemptGainNode.gain.value = attemptVolume;
		}
		if (attemptAudioEl) {
			attemptAudioEl.volume = attemptVolume;
			if (attemptVolume > 0 && attemptMuted) {
				attemptMuted = false;
				attemptAudioEl.muted = false;
			}
		}
	}

	function toggleAttemptMute() {
		attemptMuted = !attemptMuted;
		if (attemptGainNode) {
			attemptGainNode.gain.value = attemptMuted ? 0 : attemptVolume;
		}
		if (attemptAudioEl) attemptAudioEl.muted = attemptMuted;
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

	async function loadMicrophones() {
		try {
			await navigator.mediaDevices.getUserMedia({ audio: true });
			const devices = await navigator.mediaDevices.enumerateDevices();
			audioDevices = devices.filter((device) => device.kind === 'audioinput');
			if (audioDevices.length > 0 && !selectedDeviceId) {
				selectedDeviceId = audioDevices[0].deviceId;
			}
		} catch (e) {
			console.error('Failed to list microphones:', e);
		}
	}

	function stopLiveMeter() {
		if (liveMeterRaf) {
			cancelAnimationFrame(liveMeterRaf);
			liveMeterRaf = 0;
		}
		liveAudioContext?.close().catch(() => undefined);
		liveAudioContext = null;
		liveMicLevel = 0;
		liveMeterData = Array(18).fill(0);
	}

	function startLiveMeter(stream: MediaStream) {
		stopLiveMeter();
		const AudioContextCtor = window.AudioContext || (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
		if (!AudioContextCtor) return;

		const context = new AudioContextCtor();
		const source = context.createMediaStreamSource(stream);
		const analyser = context.createAnalyser();
		analyser.fftSize = 512;
		source.connect(analyser);
		const buffer = new Uint8Array(analyser.fftSize);
		liveAudioContext = context;

		function tick() {
			analyser.getByteTimeDomainData(buffer);
			let sum = 0;
			for (const value of buffer) {
				const centered = (value - 128) / 128;
				sum += centered * centered;
			}
			const rms = Math.min(1, Math.sqrt(sum / buffer.length) * 3.5);
			liveMicLevel = rms;
			liveMeterData = [...liveMeterData.slice(1), rms];
			liveMeterRaf = requestAnimationFrame(tick);
		}

		liveMeterRaf = requestAnimationFrame(tick);
	}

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
			pause();
			if (recordedUrl) URL.revokeObjectURL(recordedUrl);
			recordedBlob = null;
			recordedUrl = null;
			score = null;
			attemptReference = null;

			stream = await navigator.mediaDevices.getUserMedia({
				audio: {
					deviceId: selectedDeviceId ? { exact: selectedDeviceId } : undefined,
					echoCancellation: false,
					noiseSuppression: false,
					autoGainControl: false,
					channelCount: 1,
					sampleRate: 48000,
				},
			});
			startLiveMeter(stream);
			const recorderOptions = getRecorderOptions();
			recorder = new MediaRecorder(stream, recorderOptions);
			const activeStream = stream;
			const activeRecorder = recorder;
			const chunks: BlobPart[] = [];
			recorder.ondataavailable = (e) => {
				if (e.data.size > 0) chunks.push(e.data);
			};
			recorder.onstop = async () => {
				const blob = new Blob(chunks, { type: activeRecorder.mimeType || recorderOptions.mimeType || 'audio/webm' });
				recordedBlob = blob;
				if (recordedUrl) URL.revokeObjectURL(recordedUrl);
				recordedUrl = URL.createObjectURL(blob);
				activeStream.getTracks().forEach((t) => t.stop());
				if (recordingStopTimer) {
					clearTimeout(recordingStopTimer);
					recordingStopTimer = null;
				}
				stopLiveMeter();
				isRecording = false;

				// Decode array buffer for sample-accurate Web Audio playback
				try {
					const arrayBuffer = await blob.arrayBuffer();
					const ctx = getAttemptAudioContext();
					attemptAudioBuffer = await ctx.decodeAudioData(arrayBuffer.slice(0));
				} catch (e) {
					console.error('Failed to decode attempt audio buffer:', e);
				}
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
				if (activeRecorder.state === 'recording' && audioEl && !audioEl.ended) {
					stopRecording();
				}
			}, (activeReference.duration + 1) * 1000);
		} catch (e: any) {
			isRecording = false;
			pause();
			stopLiveMeter();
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
		stopLiveMeter();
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
			seek(0);
			step = 'done';
			showScoreModal = true;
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
		stopRecordingSync();
		stopLiveMeter();
		cleanupAudio();
		masterFile = null;
		masterUrl = null;
		videoUrl = null;
		isVideo = false;
		reference = null;
		attemptReference = null;
		score = null;
		recordedBlob = null;
		recordedUrl = null;
		error = null;
		showScoreModal = false;
		step = 'upload';
	}
</script>

<div class="studio-app">
	<!-- Studio Navigation / Top Bar -->
	<header class="studio-navbar">
		<div class="navbar-left">
			<div class="studio-logo-badge">
				<span class="logo-icon">▲</span>
				<span class="logo-text">ABHYAS</span>
				<span class="logo-sub">DAW STUDIO</span>
			</div>
			<div class="studio-status-indicator">
				<span class="status-dot" class:recording={isRecording} class:playing={isPlaying}></span>
				<span class="status-label">
					{#if isRecording}
						RECORDING TAKE
					{:else if isPlaying}
						PLAYBACK ACTIVE
					{:else if reference}
						STUDIO READY
					{:else}
						OFFLINE / STANDBY
					{/if}
				</span>
			</div>
		</div>

		{#if reference && masterFile}
			<div class="navbar-center">
				<div class="session-pill">
					<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2">
						<path d="M9 18V5l12-2v13" />
						<circle cx="6" cy="18" r="3" />
						<circle cx="18" cy="16" r="3" />
					</svg>
					<span class="session-filename">{masterFile.name}</span>
					<span class="session-dur">({reference.duration.toFixed(1)}s)</span>
				</div>
			</div>
		{/if}

		<div class="navbar-right">
			{#if masterFile}
				<button class="nav-btn-secondary" onclick={resetAll} title="Reset session and load new audio/video">
					<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
						<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" />
						<path d="M3 3v5h5" />
					</svg>
					<span>New Session</span>
				</button>
			{/if}
		</div>
	</header>

	{#if error}
		<div class="studio-error-banner">
			<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
				<circle cx="12" cy="12" r="10" />
				<line x1="12" y1="8" x2="12" y2="12" />
				<line x1="12" y1="16" x2="12.01" y2="16" />
			</svg>
			<span>{error}</span>
			<button class="dismiss-btn" onclick={() => (error = null)}>×</button>
		</div>
	{/if}

	<main class="studio-main">
		<!-- Upload / Session Initialization View -->
		{#if !reference}
			<div class="upload-stage-container">
				<div class="upload-card">
					<div class="upload-card-header">
						<div class="booth-badge">SESSION INITIALIZER</div>
						<h2 class="upload-main-title">Import Vocal Master Track</h2>
						<p class="upload-main-desc">
							Load audio or video dialogue to begin pitch contour tracking, subtitle synchronization, and vocal shadowing.
						</p>
					</div>

					{#if !masterFile}
						<UploadZone onFile={onMasterFile} />
					{:else}
						<div class="file-preview-card">
							<div class="file-type-icon">
								{#if isVideo}
									<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2">
										<rect x="2" y="2" width="20" height="20" rx="2.18" ry="2.18" />
										<line x1="7" y1="2" x2="7" y2="22" />
										<line x1="17" y1="2" x2="17" y2="22" />
										<line x1="2" y1="12" x2="22" y2="12" />
									</svg>
								{:else}
									<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2">
										<path d="M9 18V5l12-2v13" />
										<circle cx="6" cy="18" r="3" />
										<circle cx="18" cy="16" r="3" />
									</svg>
								{/if}
							</div>
							<div class="file-meta">
								<div class="file-title">{masterFile.name}</div>
								<div class="file-details">
									<span>{isVideo ? 'Video Master' : 'Audio Track'}</span>
									<span class="dot-separator">•</span>
									<span>{(masterFile.size / (1024 * 1024)).toFixed(2)} MB</span>
								</div>
							</div>
							<button class="change-file-btn" onclick={resetAll}>Change</button>
						</div>

						<div class="analyze-action-row">
							<button class="btn-analyze-large" onclick={analyze} disabled={loading}>
								{#if loading}
									<span class="spinner"></span>
									<span>Extracting Phonemes & Pitch...</span>
								{:else}
									<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
										<polygon points="5 3 19 12 5 21 5 3" />
									</svg>
									<span>Analyze & Launch Studio</span>
								{/if}
							</button>
						</div>
					{/if}
				</div>
			</div>
		{:else}
			<!-- 3-TIER PROFESSIONAL DAW WORKSPACE -->
			<div class="daw-workspace">
				<!-- TIER 1: TOP STAGE (2-COLUMN GRID, ~48% HEIGHT) -->
				<section class="top-stage-grid">
					<!-- LEFT: Stage / Master Video Preview & Floating Karaoke Subtitle -->
					<div class="stage-panel master-stage">
						<div class="panel-header stage-header">
							<div class="panel-tag">
								<span class="tag-accent-bar blue"></span>
								<span>{isVideo ? 'MASTER VIDEO PREVIEW' : 'MASTER AUDIO BOOTH'}</span>
							</div>
							<div class="stage-timecode">
								{formatTimecode(currentTime)} / {formatTimecode(getPlaybackDuration())}
							</div>
						</div>

						<div class="stage-display-viewport">
							{#if isVideo && videoUrl}
								<video
									class="master-video-el"
									src={videoUrl}
									playsinline
									muted
									bind:this={videoEl}
								></video>
							{:else}
								<!-- DAW Audio Booth Stage Visualizer -->
								<div class="audio-booth-stage">
									<div class="booth-soundwave-graphic">
										<div class="soundwave-core" class:active={isPlaying}>
											<span class="pulse-ring r1"></span>
											<span class="pulse-ring r2"></span>
											<span class="pulse-ring r3"></span>
											<div class="mic-glyph">
												<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2">
													<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" />
													<path d="M19 10v2a7 7 0 0 1-14 0v-2" />
													<line x1="12" y1="19" x2="12" y2="23" />
													<line x1="8" y1="23" x2="16" y2="23" />
												</svg>
											</div>
										</div>
									</div>
									<div class="audio-booth-title">{masterFile?.name}</div>
								</div>
							{/if}

							<!-- Floating Real-Time Karaoke Subtitle Overlay -->
							<div class="karaoke-subtitle-overlay" aria-live="polite">
								{#if currentSentenceWords.length > 0}
									<div class="karaoke-words-container">
										{#each currentSentenceWords as w}
											{@const isActive = currentTime >= w.start && currentTime <= w.end}
											{@const isSpoken = currentTime > w.end}
											<span
												class="karaoke-word"
												class:active={isActive}
												class:spoken={isSpoken}
											>
												{w.word}
											</span>
										{/each}
									</div>
								{:else if activeSentenceText}
									<p class="karaoke-fallback-text">{activeSentenceText}</p>
								{/if}
							</div>
						</div>

						<!-- Hidden Attempt Audio Element -->
						<audio
							src={recordedUrl ?? ''}
							bind:this={attemptAudioEl}
							onloadedmetadata={() => seek(currentTime)}
						></audio>
					</div>

					<!-- RIGHT: Dialogue Segments Panel (Cue Cards) -->
					<div class="stage-panel dialogue-panel">
						<div class="panel-header dialogue-header">
							<div class="panel-tag">
								<span class="tag-accent-bar orange"></span>
								<span>DIALOGUE CUES</span>
								<span class="count-pill">{sentences.length}</span>
							</div>

							<button class="btn-select-all" onclick={toggleSelectAll} title="Select all segments or isolate single">
								<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
									{#if isAllSelected}
										<rect x="3" y="3" width="18" height="18" rx="2" ry="2" />
										<line x1="9" y1="9" x2="15" y2="15" />
										<line x1="15" y1="9" x2="9" y2="15" />
									{:else}
										<polyline points="9 11 12 14 22 4" />
										<path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
									{/if}
								</svg>
								<span>{isAllSelected ? 'Reset Selection' : 'Select All'}</span>
							</button>
						</div>

						<!-- Unified Scrolling List of Cue Cards -->
						<div class="cue-cards-scroller" role="list" aria-label="Dialogue segments list">
							{#each sentences as sentence}
								{@const isSelected = selectedSentenceIds.includes(sentence.id)}
								{@const isIsolated = selectedSentenceIds.length === 1 && selectedSentenceIds[0] === sentence.id}
								{@const currentAbsoluteTime = practiceRange.start + currentTime}
								{@const isSpeaking = isPlaying && currentAbsoluteTime >= sentence.start && currentAbsoluteTime <= sentence.end}
								{@const indexStr = String(sentence.index + 1).padStart(2, '0')}
								{@const durationStr = (sentence.end - sentence.start).toFixed(1)}

								<!-- svelte-ignore a11y_click_events_have_key_events -->
								<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
								<div
									class="cue-card"
									class:selected={isSelected}
									class:isolated={isIsolated}
									class:speaking={isSpeaking}
									role="listitem"
									onclick={() => selectSentence(sentence.id)}
								>
									<div class="cue-card-top">
										<!-- svelte-ignore a11y_click_events_have_key_events -->
										<!-- svelte-ignore a11y_no_static_element_interactions -->
										<div class="cue-checkbox-cell" onclick={(e) => e.stopPropagation()}>
											<input
												type="checkbox"
												id={`cue-${sentence.id}`}
												class="cue-custom-checkbox"
												checked={isSelected}
												onchange={() => toggleSentence(sentence)}
											/>
										</div>

										<span class="cue-index-badge">{indexStr}</span>

										<span class="cue-timerange">
											{sentence.start.toFixed(1)}s – {sentence.end.toFixed(1)}s
											<span class="cue-duration-sub">({durationStr}s)</span>
										</span>

										{#if isSpeaking}
											<div class="cue-playing-pill">
												<span class="speaking-wave"></span>
												<span>LIVE</span>
											</div>
										{/if}
									</div>

									<p class="cue-sentence-text">{sentence.text}</p>
								</div>
							{/each}
						</div>
					</div>
				</section>

				<!-- TIER 2: MIDDLE SHELF (PHONETIC VISUALIZER & TIMELINE COMPONENT) -->
				<section class="middle-shelf-section">
					{#if activeReference}
						<Timeline
							reference={activeReference}
							comparisonReference={attemptReference}
							{currentTime}
							{isPlaying}
							onSeek={seek}
							onPlay={play}
							onPause={pause}
						/>
					{/if}
				</section>

				<!-- TIER 3: BOTTOM STUDIO DOCK (TRANSPORT, MIXERS, MIC & SCORE) -->
				<footer class="bottom-studio-dock">
					<!-- 1. Transport Controls -->
					<div class="dock-block transport-dock">
						<div class="transport-buttons">
							<!-- Circular Record Button with Pulse Animation -->
							<button
								type="button"
								class="btn-studio-record"
								class:recording={isRecording}
								onclick={isRecording ? stopRecording : startRecording}
								title={isRecording ? 'Stop Recording' : recordedBlob ? 'Record New Take' : 'Start Recording'}
								aria-label={isRecording ? 'Stop Recording' : 'Record'}
							>
								{#if isRecording}
									<span class="rec-square"></span>
								{:else}
									<span class="rec-circle"></span>
								{/if}
							</button>

							<!-- Circular Play/Pause Button -->
							<button
								type="button"
								class="btn-studio-play"
								onclick={isPlaying ? pause : play}
								title={isPlaying ? 'Pause Playback' : 'Play'}
								aria-label={isPlaying ? 'Pause' : 'Play'}
							>
								{#if isPlaying}
									<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
										<rect x="6" y="4" width="4" height="16" rx="1" />
										<rect x="14" y="4" width="4" height="16" rx="1" />
									</svg>
								{:else}
									<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
										<polygon points="5 3 19 12 5 21 5 3" />
									</svg>
								{/if}
							</button>
						</div>

						<div class="transport-readout">
							<div class="timecode-main">{formatTimecode(currentTime)}</div>
							<div class="timecode-total">/ {formatTimecode(getPlaybackDuration())}</div>
						</div>

						<!-- Compare Attempt Button -->
						{#if recordedBlob}
							<button
								type="button"
								class="btn-studio-compare"
								onclick={compare}
								disabled={loading || isRecording}
								title="Compare vocal attempt against master track"
							>
								{#if loading}
									<span class="spinner-small"></span>
									<span>Comparing...</span>
								{:else}
									<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
										<path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6" />
									</svg>
									<span>Compare Take</span>
								{/if}
							</button>
						{/if}
					</div>

					<!-- 2. Track Mixers -->
					<div class="dock-block mixer-dock">
						<!-- Master Channel Strip -->
						<div class="channel-strip">
							<div class="channel-header">
								<span class="track-dot master"></span>
								<span class="track-name">Master</span>
							</div>
							<button
								type="button"
								class="btn-track-mute"
								class:muted={masterMuted}
								onclick={toggleMasterMute}
							>
								{masterMuted ? 'UNMUTE' : 'MUTE'}
							</button>
							<div class="slider-with-label">
								<input
									type="range"
									min="0"
									max="1"
									step="0.05"
									value={masterVolume}
									oninput={(e) => setMasterVolume(Number((e.currentTarget as HTMLInputElement).value))}
									aria-label="Master volume"
								/>
								<span class="fader-val">{Math.round(masterVolume * 100)}%</span>
							</div>
						</div>

						<!-- Attempt Channel Strip -->
						<div class="channel-strip" class:disabled={!recordedUrl}>
							<div class="channel-header">
								<span class="track-dot attempt"></span>
								<span class="track-name">Attempt</span>
							</div>
							<button
								type="button"
								class="btn-track-mute"
								class:muted={attemptMuted}
								disabled={!recordedUrl}
								onclick={toggleAttemptMute}
							>
								{attemptMuted ? 'UNMUTE' : 'MUTE'}
							</button>
							<div class="slider-with-label">
								<input
									type="range"
									min="0"
									max="1"
									step="0.05"
									disabled={!recordedUrl}
									value={attemptVolume}
									oninput={(e) => setAttemptVolume(Number((e.currentTarget as HTMLInputElement).value))}
									aria-label="Attempt volume"
								/>
								<span class="fader-val">{recordedUrl ? `${Math.round(attemptVolume * 100)}%` : '--'}</span>
							</div>
						</div>
					</div>

					<!-- 3. Mic Selector & VU Meter -->
					<div class="dock-block mic-vu-dock">
						<div class="mic-selector-compact">
							<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#94a3b8" stroke-width="2">
								<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" />
								<path d="M19 10v2a7 7 0 0 1-14 0v-2" />
								<line x1="12" y1="19" x2="12" y2="23" />
								<line x1="8" y1="23" x2="16" y2="23" />
							</svg>
							<select
								class="studio-mic-select"
								bind:value={selectedDeviceId}
								disabled={isRecording}
								aria-label="Audio input device"
							>
								{#if audioDevices.length === 0}
									<option value="">Default Microphone</option>
								{:else}
									{#each audioDevices as device, i}
										<option value={device.deviceId}>
											{device.label || `Microphone ${i + 1}`}
										</option>
									{/each}
								{/if}
							</select>
						</div>

						<!-- Live Audio Level VU Meter (18 LED segments) -->
						<div class="live-vu-meter" aria-label="Microphone input level">
							{#each Array(18) as _, index}
								{@const threshold = index / 18}
								{@const isLit = isRecording && liveMicLevel >= threshold}
								{@const isGreen = index < 12}
								{@const isYellow = index >= 12 && index < 15}
								{@const isRed = index >= 15}
								<span
									class="vu-led"
									class:lit={isLit}
									class:green={isGreen}
									class:yellow={isYellow}
									class:red={isRed}
								></span>
							{/each}
						</div>
					</div>

					<!-- 4. Score Badge & Modal Trigger -->
					<div class="dock-block score-dock">
						{#if score}
							{@const overall = Math.round(score.overall)}
							{@const isExcellent = overall >= 80}
							{@const isGood = overall >= 60 && overall < 80}
							<button
								type="button"
								class="score-status-pill"
								class:excellent={isExcellent}
								class:good={isGood}
								class:poor={!isExcellent && !isGood}
								onclick={() => (showScoreModal = !showScoreModal)}
								title="Click to view detailed vocal score analysis"
							>
								<div class="score-pill-dot"></div>
								<div class="score-pill-text">
									<span class="score-pct">{overall}%</span>
									<span class="score-label">MATCH</span>
								</div>
								<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
									<polyline points="6 9 12 15 18 9" />
								</svg>
							</button>
						{:else}
							<div class="score-placeholder-pill">
								<span>AWAITING TAKE</span>
							</div>
						{/if}
					</div>
				</footer>

				<!-- Detailed Score Modal / Inspector Popover -->
				{#if showScoreModal && score}
					<!-- svelte-ignore a11y_click_events_have_key_events -->
					<!-- svelte-ignore a11y_no_static_element_interactions -->
					<div class="score-modal-backdrop" onclick={() => (showScoreModal = false)}>
						<div class="score-modal-card" onclick={(e) => e.stopPropagation()}>
							<div class="modal-card-header">
								<div class="modal-title-group">
									<span class="modal-tag">VOCAL ANALYSIS REPORT</span>
									<h3 class="modal-main-title">Acoustic Evaluation</h3>
								</div>
								<button class="modal-close-btn" onclick={() => (showScoreModal = false)}>×</button>
							</div>
							<ScoreCard {score} />
						</div>
					</div>
				{/if}
			</div>
		{/if}
	</main>
</div>

<style>
	/* --- App Shell & Layout --- */
	.studio-app {
		display: flex;
		flex-direction: column;
		min-height: 100vh;
		background: #090a0f;
		color: #f1f5f9;
		font-family: 'SF Pro Display', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
	}

	.studio-navbar {
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 12px 24px;
		background: #0d0f17;
		border-bottom: 1px solid #1e2029;
		height: 56px;
	}

	.navbar-left {
		display: flex;
		align-items: center;
		gap: 20px;
	}

	.studio-logo-badge {
		display: flex;
		align-items: center;
		gap: 8px;
	}

	.logo-icon {
		color: #38bdf8;
		font-size: 14px;
	}

	.logo-text {
		font-size: 16px;
		font-weight: 800;
		letter-spacing: 2px;
		color: #fff;
	}

	.logo-sub {
		font-size: 10px;
		font-weight: 700;
		letter-spacing: 1.5px;
		color: #38bdf8;
		background: rgba(56, 189, 248, 0.12);
		padding: 2px 6px;
		border-radius: 4px;
		border: 1px solid rgba(56, 189, 248, 0.25);
	}

	.studio-status-indicator {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 4px 10px;
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 20px;
	}

	.status-dot {
		width: 7px;
		height: 7px;
		border-radius: 50%;
		background: #22c55e;
		box-shadow: 0 0 6px #22c55e;
	}

	.status-dot.recording {
		background: #ef4444;
		box-shadow: 0 0 8px #ef4444;
		animation: pulse-red 1s infinite;
	}

	.status-dot.playing {
		background: #38bdf8;
		box-shadow: 0 0 8px #38bdf8;
	}

	@keyframes pulse-red {
		0%, 100% { transform: scale(1); opacity: 1; }
		50% { transform: scale(1.3); opacity: 0.6; }
	}

	.status-label {
		font-size: 10px;
		font-weight: 700;
		letter-spacing: 1px;
		color: #94a3b8;
		font-family: monospace;
	}

	.navbar-center {
		display: flex;
		align-items: center;
	}

	.session-pill {
		display: flex;
		align-items: center;
		gap: 8px;
		background: #11131a;
		border: 1px solid #1e2029;
		padding: 4px 14px;
		border-radius: 20px;
		font-size: 12px;
	}

	.session-filename {
		color: #e2e8f0;
		font-weight: 600;
		max-width: 260px;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.session-dur {
		color: #64748b;
		font-family: monospace;
	}

	.nav-btn-secondary {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		background: #11131a;
		border: 1px solid #1e2029;
		color: #94a3b8;
		border-radius: 6px;
		padding: 6px 12px;
		font-size: 12px;
		font-weight: 600;
		cursor: pointer;
		transition: all 0.15s ease;
	}

	.nav-btn-secondary:hover {
		background: #181b26;
		border-color: #2e3448;
		color: #f1f5f9;
	}

	.studio-error-banner {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 10px 24px;
		background: rgba(239, 68, 68, 0.12);
		border-bottom: 1px solid rgba(239, 68, 68, 0.3);
		color: #f87171;
		font-size: 13px;
	}

	.dismiss-btn {
		background: none;
		border: none;
		color: #f87171;
		font-size: 18px;
		margin-left: auto;
		cursor: pointer;
	}

	.studio-main {
		flex: 1;
		display: flex;
		flex-direction: column;
		padding: 16px 20px 20px;
		width: 100%;
		box-sizing: border-box;
	}

	/* --- Upload Stage --- */
	.upload-stage-container {
		display: flex;
		align-items: center;
		justify-content: center;
		flex: 1;
		padding: 40px 0;
	}

	.upload-card {
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 16px;
		padding: 40px;
		max-width: 640px;
		width: 100%;
		box-shadow: 0 10px 30px rgba(0, 0, 0, 0.4);
	}

	.upload-card-header {
		text-align: center;
		margin-bottom: 28px;
	}

	.booth-badge {
		display: inline-block;
		font-size: 10px;
		font-weight: 700;
		letter-spacing: 2px;
		color: #38bdf8;
		background: rgba(56, 189, 248, 0.1);
		padding: 4px 10px;
		border-radius: 4px;
		border: 1px solid rgba(56, 189, 248, 0.2);
		margin-bottom: 12px;
	}

	.upload-main-title {
		font-size: 24px;
		font-weight: 700;
		color: #f8fafc;
		margin: 0 0 8px;
	}

	.upload-main-desc {
		font-size: 13px;
		color: #94a3b8;
		line-height: 1.6;
		margin: 0;
	}

	.file-preview-card {
		display: flex;
		align-items: center;
		gap: 16px;
		background: #141722;
		border: 1px solid #1e2436;
		border-radius: 10px;
		padding: 16px 20px;
		margin-bottom: 20px;
	}

	.file-type-icon {
		width: 44px;
		height: 44px;
		border-radius: 8px;
		background: rgba(56, 189, 248, 0.1);
		display: flex;
		align-items: center;
		justify-content: center;
		flex-shrink: 0;
	}

	.file-meta {
		flex: 1;
		min-width: 0;
	}

	.file-title {
		font-size: 14px;
		font-weight: 600;
		color: #f1f5f9;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.file-details {
		font-size: 12px;
		color: #64748b;
		margin-top: 2px;
	}

	.dot-separator {
		margin: 0 6px;
	}

	.change-file-btn {
		background: none;
		border: none;
		color: #38bdf8;
		font-size: 13px;
		font-weight: 600;
		cursor: pointer;
		padding: 4px 8px;
	}

	.change-file-btn:hover {
		text-decoration: underline;
	}

	.analyze-action-row {
		display: flex;
	}

	.btn-analyze-large {
		width: 100%;
		display: flex;
		align-items: center;
		justify-content: center;
		gap: 10px;
		background: #38bdf8;
		color: #090a0f;
		border: none;
		border-radius: 8px;
		padding: 14px 24px;
		font-size: 15px;
		font-weight: 700;
		cursor: pointer;
		transition: all 0.15s ease;
		box-shadow: 0 4px 14px rgba(56, 189, 248, 0.3);
	}

	.btn-analyze-large:hover:not(:disabled) {
		background: #25b4f4;
		transform: translateY(-1px);
	}

	.btn-analyze-large:disabled {
		opacity: 0.6;
		cursor: not-allowed;
	}

	.spinner {
		width: 16px;
		height: 16px;
		border: 2px solid rgba(0, 0, 0, 0.2);
		border-top-color: #000;
		border-radius: 50%;
		animation: spin 0.6s linear infinite;
	}

	@keyframes spin {
		to { transform: rotate(360deg); }
	}

	/* --- DAW Workspace Structure --- */
	.daw-workspace {
		display: flex;
		flex-direction: column;
		gap: 16px;
		flex: 1;
	}

	/* --- TIER 1: TOP STAGE (2-COLUMN GRID) --- */
	.top-stage-grid {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 16px;
		min-height: 420px;
		height: 48vh;
		max-height: 520px;
	}

	.stage-panel {
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 12px;
		display: flex;
		flex-direction: column;
		overflow: hidden;
		box-shadow: 0 4px 20px rgba(0, 0, 0, 0.25);
	}

	.panel-header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 10px 16px;
		background: #141722;
		border-bottom: 1px solid #1e2029;
		height: 40px;
		flex-shrink: 0;
	}

	.panel-tag {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: 11px;
		font-weight: 700;
		letter-spacing: 1px;
		color: #94a3b8;
	}

	.tag-accent-bar {
		width: 3px;
		height: 14px;
		border-radius: 1.5px;
	}

	.tag-accent-bar.blue {
		background: #38bdf8;
	}

	.tag-accent-bar.orange {
		background: #fb923c;
	}

	.count-pill {
		background: #1e2436;
		color: #cbd5e1;
		font-size: 10px;
		font-family: monospace;
		padding: 1px 6px;
		border-radius: 10px;
	}

	.stage-timecode {
		font-family: monospace;
		font-size: 11.5px;
		font-weight: 600;
		color: #38bdf8;
		background: #0d0f17;
		padding: 2px 8px;
		border-radius: 4px;
		border: 1px solid #1e2436;
	}

	/* Left: Video / Audio Booth Viewport */
	.stage-display-viewport {
		position: relative;
		flex: 1;
		background: #000;
		display: flex;
		align-items: center;
		justify-content: center;
		overflow: hidden;
	}

	.master-video-el {
		width: 100%;
		height: 100%;
		object-fit: contain;
		display: block;
	}

	.audio-booth-stage {
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 20px;
		height: 100%;
		width: 100%;
		background: radial-gradient(circle at center, #141824 0%, #08090e 80%);
	}

	.soundwave-core {
		position: relative;
		width: 80px;
		height: 80px;
		display: flex;
		align-items: center;
		justify-content: center;
	}

	.mic-glyph {
		width: 60px;
		height: 60px;
		border-radius: 50%;
		background: #11131a;
		border: 1px solid #1e2029;
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 2;
	}

	.pulse-ring {
		position: absolute;
		border-radius: 50%;
		border: 1px solid rgba(56, 189, 248, 0.4);
		pointer-events: none;
	}

	.soundwave-core.active .r1 {
		width: 76px;
		height: 76px;
		animation: pulse-wave 1.8s ease-out infinite;
	}

	.soundwave-core.active .r2 {
		width: 96px;
		height: 96px;
		animation: pulse-wave 1.8s ease-out 0.6s infinite;
	}

	.soundwave-core.active .r3 {
		width: 120px;
		height: 120px;
		animation: pulse-wave 1.8s ease-out 1.2s infinite;
	}

	@keyframes pulse-wave {
		0% { transform: scale(0.6); opacity: 0.8; }
		100% { transform: scale(1.4); opacity: 0; }
	}

	.audio-booth-title {
		font-size: 13px;
		font-weight: 600;
		color: #94a3b8;
		max-width: 80%;
		text-align: center;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	/* Floating Real-Time Karaoke Subtitle Overlay */
	.karaoke-subtitle-overlay {
		position: absolute;
		bottom: 18px;
		left: 50%;
		transform: translateX(-50%);
		width: 90%;
		max-width: 580px;
		background: rgba(9, 10, 15, 0.88);
		backdrop-filter: blur(14px);
		-webkit-backdrop-filter: blur(14px);
		border: 1px solid rgba(255, 255, 255, 0.12);
		border-radius: 24px;
		padding: 10px 22px;
		text-align: center;
		box-shadow: 0 8px 24px rgba(0, 0, 0, 0.6);
		z-index: 10;
		pointer-events: none;
	}

	.karaoke-words-container {
		display: flex;
		flex-wrap: wrap;
		gap: 6px 10px;
		justify-content: center;
		align-items: center;
	}

	.karaoke-word {
		font-size: 17px;
		font-weight: 600;
		color: #475569;
		transition: color 0.1s ease, transform 0.1s ease, text-shadow 0.1s ease;
		display: inline-block;
	}

	.karaoke-word.spoken {
		color: #94a3b8;
	}

	.karaoke-word.active {
		color: #38bdf8;
		font-weight: 800;
		transform: scale(1.15);
		text-shadow: 0 0 14px rgba(56, 189, 248, 0.85);
	}

	.karaoke-fallback-text {
		margin: 0;
		font-size: 16px;
		font-weight: 600;
		color: #f1f5f9;
	}

	/* Right: Dialogue Segments Panel */
	.btn-select-all {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		background: #0d0f17;
		border: 1px solid #1e2436;
		color: #94a3b8;
		padding: 4px 10px;
		border-radius: 6px;
		font-size: 11px;
		font-weight: 600;
		cursor: pointer;
		transition: all 0.15s ease;
	}

	.btn-select-all:hover {
		background: #181d2c;
		border-color: #38bdf8;
		color: #f1f5f9;
	}

	.cue-cards-scroller {
		flex: 1;
		overflow-y: auto;
		padding: 12px;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}

	.cue-card {
		background: #141722;
		border: 1px solid #1e2436;
		border-radius: 8px;
		padding: 12px 14px;
		cursor: pointer;
		transition: all 0.15s ease;
		display: flex;
		flex-direction: column;
		gap: 8px;
		user-select: none;
	}

	.cue-card:hover {
		background: #181d2c;
		border-color: #2e3852;
		transform: translateY(-1px);
	}

	.cue-card.selected {
		border-color: #38bdf8;
		background: #131d2b;
		box-shadow: inset 0 0 0 1px rgba(56, 189, 248, 0.2);
	}

	.cue-card.isolated {
		border-color: #38bdf8;
		box-shadow: 0 0 12px rgba(56, 189, 248, 0.15), inset 0 0 0 1px #38bdf8;
	}

	.cue-card.speaking {
		border-color: #22c55e;
		box-shadow: 0 0 12px rgba(34, 197, 94, 0.2);
	}

	.cue-card-top {
		display: flex;
		align-items: center;
		gap: 10px;
	}

	.cue-checkbox-cell {
		display: flex;
		align-items: center;
		justify-content: center;
	}

	.cue-custom-checkbox {
		width: 16px;
		height: 16px;
		accent-color: #38bdf8;
		cursor: pointer;
		margin: 0;
	}

	.cue-index-badge {
		font-family: monospace;
		font-size: 11px;
		font-weight: 700;
		color: #38bdf8;
		background: #0d121c;
		border: 1px solid rgba(56, 189, 248, 0.25);
		padding: 2px 6px;
		border-radius: 4px;
	}

	.cue-timerange {
		font-family: monospace;
		font-size: 11.5px;
		color: #94a3b8;
	}

	.cue-duration-sub {
		color: #64748b;
		margin-left: 2px;
	}

	.cue-playing-pill {
		margin-left: auto;
		display: flex;
		align-items: center;
		gap: 5px;
		background: rgba(34, 197, 94, 0.12);
		border: 1px solid rgba(34, 197, 94, 0.3);
		color: #22c55e;
		font-size: 9.5px;
		font-weight: 700;
		letter-spacing: 0.5px;
		padding: 2px 7px;
		border-radius: 4px;
		font-family: monospace;
	}

	.speaking-wave {
		width: 5px;
		height: 5px;
		border-radius: 50%;
		background: #22c55e;
		animation: pulse-red 0.8s infinite;
	}

	.cue-sentence-text {
		margin: 0;
		color: #e2e8f0;
		font-size: 13.5px;
		line-height: 1.45;
		font-weight: 500;
	}

	/* --- TIER 2: MIDDLE SHELF --- */
	.middle-shelf-section {
		display: flex;
		flex-direction: column;
	}

	/* --- TIER 3: BOTTOM STUDIO DOCK --- */
	.bottom-studio-dock {
		display: grid;
		grid-template-columns: auto 1fr auto auto;
		gap: 16px;
		align-items: center;
		padding: 14px 20px;
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 12px;
		box-shadow: 0 4px 20px rgba(0, 0, 0, 0.3);
	}

	.dock-block {
		display: flex;
		align-items: center;
		gap: 14px;
	}

	/* 1. Transport */
	.transport-buttons {
		display: flex;
		align-items: center;
		gap: 10px;
	}

	.btn-studio-record {
		width: 44px;
		height: 44px;
		border-radius: 50%;
		background: #181b24;
		border: 2px solid #ef4444;
		display: flex;
		align-items: center;
		justify-content: center;
		cursor: pointer;
		transition: all 0.2s ease;
		position: relative;
	}

	.btn-studio-record:hover {
		background: #222634;
		box-shadow: 0 0 14px rgba(239, 68, 68, 0.4);
	}

	.rec-circle {
		width: 16px;
		height: 16px;
		border-radius: 50%;
		background: #ef4444;
	}

	.btn-studio-record.recording {
		background: #ef4444;
		box-shadow: 0 0 18px rgba(239, 68, 68, 0.8);
		animation: pulse-red 1s infinite;
	}

	.rec-square {
		width: 14px;
		height: 14px;
		border-radius: 2px;
		background: #fff;
	}

	.btn-studio-play {
		width: 44px;
		height: 44px;
		border-radius: 50%;
		background: #38bdf8;
		color: #090a0f;
		border: none;
		display: flex;
		align-items: center;
		justify-content: center;
		cursor: pointer;
		transition: all 0.15s ease;
		box-shadow: 0 0 12px rgba(56, 189, 248, 0.3);
	}

	.btn-studio-play:hover {
		background: #25b4f4;
		transform: scale(1.05);
	}

	.transport-readout {
		display: flex;
		align-items: baseline;
		gap: 4px;
		background: #0d0f17;
		padding: 6px 12px;
		border-radius: 6px;
		border: 1px solid #1e2436;
		font-family: monospace;
	}

	.timecode-main {
		font-size: 15px;
		font-weight: 700;
		color: #f1f5f9;
	}

	.timecode-total {
		font-size: 12px;
		color: #64748b;
	}

	.btn-studio-compare {
		display: inline-flex;
		align-items: center;
		gap: 7px;
		background: #1e2436;
		border: 1px solid #38bdf8;
		color: #38bdf8;
		padding: 8px 14px;
		border-radius: 6px;
		font-size: 12.5px;
		font-weight: 700;
		cursor: pointer;
		transition: all 0.15s ease;
		box-shadow: 0 0 10px rgba(56, 189, 248, 0.15);
	}

	.btn-studio-compare:hover:not(:disabled) {
		background: #38bdf8;
		color: #090a0f;
	}

	.btn-studio-compare:disabled {
		opacity: 0.5;
		cursor: not-allowed;
	}

	.spinner-small {
		width: 12px;
		height: 12px;
		border: 2px solid currentColor;
		border-top-color: transparent;
		border-radius: 50%;
		animation: spin 0.6s linear infinite;
	}

	/* 2. Mixer Section */
	.mixer-dock {
		display: flex;
		gap: 16px;
		padding: 0 12px;
		border-left: 1px solid #1e2029;
		border-right: 1px solid #1e2029;
	}

	.channel-strip {
		display: flex;
		align-items: center;
		gap: 10px;
		background: #141722;
		border: 1px solid #1e2436;
		padding: 6px 12px;
		border-radius: 8px;
		flex: 1;
		min-width: 170px;
	}

	.channel-strip.disabled {
		opacity: 0.4;
	}

	.channel-header {
		display: flex;
		align-items: center;
		gap: 6px;
		min-width: 62px;
	}

	.track-dot {
		width: 8px;
		height: 8px;
		border-radius: 50%;
	}

	.track-dot.master {
		background: #38bdf8;
		box-shadow: 0 0 6px #38bdf8;
	}

	.track-dot.attempt {
		background: #fb923c;
		box-shadow: 0 0 6px #fb923c;
	}

	.track-name {
		font-size: 11px;
		font-weight: 700;
		color: #cbd5e1;
		text-transform: uppercase;
		letter-spacing: 0.5px;
	}

	.btn-track-mute {
		background: #1e2230;
		border: 1px solid #2e3448;
		color: #94a3b8;
		font-size: 9.5px;
		font-weight: 700;
		letter-spacing: 0.5px;
		padding: 3px 6px;
		border-radius: 4px;
		cursor: pointer;
	}

	.btn-track-mute.muted {
		background: #ef4444;
		border-color: #ef4444;
		color: #fff;
	}

	.slider-with-label {
		display: flex;
		align-items: center;
		gap: 8px;
		flex: 1;
	}

	.slider-with-label input[type="range"] {
		flex: 1;
		min-width: 60px;
	}

	.fader-val {
		font-size: 10.5px;
		font-weight: 700;
		font-family: monospace;
		color: #94a3b8;
		min-width: 28px;
		text-align: right;
	}

	/* 3. Mic & VU Meter */
	.mic-vu-dock {
		display: flex;
		flex-direction: column;
		gap: 6px;
		min-width: 160px;
	}

	.mic-selector-compact {
		display: flex;
		align-items: center;
		gap: 6px;
		background: #141722;
		border: 1px solid #1e2436;
		padding: 4px 8px;
		border-radius: 6px;
	}

	.studio-mic-select {
		background: none;
		border: none;
		color: #cbd5e1;
		font-size: 11px;
		font-weight: 500;
		width: 100%;
		outline: none;
		cursor: pointer;
	}

	.studio-mic-select option {
		background: #11131a;
		color: #f1f5f9;
	}

	.live-vu-meter {
		display: flex;
		gap: 3px;
		height: 10px;
		background: #0d0f17;
		padding: 2px 4px;
		border-radius: 4px;
		border: 1px solid #1e2436;
		align-items: center;
	}

	.vu-led {
		flex: 1;
		height: 6px;
		border-radius: 1px;
		background: #181d28;
		transition: background 0.05s ease;
	}

	.vu-led.green.lit {
		background: #22c55e;
		box-shadow: 0 0 4px #22c55e;
	}

	.vu-led.yellow.lit {
		background: #eab308;
		box-shadow: 0 0 4px #eab308;
	}

	.vu-led.red.lit {
		background: #ef4444;
		box-shadow: 0 0 5px #ef4444;
	}

	/* 4. Score Status Pill */
	.score-status-pill {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 8px 14px;
		border-radius: 8px;
		border: 1px solid;
		cursor: pointer;
		transition: all 0.15s ease;
		background: #141722;
	}

	.score-status-pill.excellent {
		border-color: rgba(34, 197, 94, 0.4);
		color: #22c55e;
	}

	.score-status-pill.good {
		border-color: rgba(251, 146, 60, 0.4);
		color: #fb923c;
	}

	.score-status-pill.poor {
		border-color: rgba(239, 68, 68, 0.4);
		color: #ef4444;
	}

	.score-status-pill:hover {
		transform: translateY(-1px);
		box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
	}

	.score-pill-dot {
		width: 8px;
		height: 8px;
		border-radius: 50%;
		background: currentColor;
		box-shadow: 0 0 6px currentColor;
	}

	.score-pill-text {
		display: flex;
		align-items: baseline;
		gap: 4px;
	}

	.score-pct {
		font-size: 15px;
		font-weight: 800;
		font-family: monospace;
	}

	.score-label {
		font-size: 9.5px;
		font-weight: 700;
		letter-spacing: 0.5px;
		color: #94a3b8;
	}

	.score-placeholder-pill {
		display: flex;
		align-items: center;
		padding: 8px 14px;
		border-radius: 8px;
		background: #141722;
		border: 1px solid #1e2436;
		color: #64748b;
		font-size: 10.5px;
		font-weight: 700;
		letter-spacing: 1px;
		font-family: monospace;
	}

	/* --- Detailed Score Modal --- */
	.score-modal-backdrop {
		position: fixed;
		inset: 0;
		background: rgba(0, 0, 0, 0.75);
		backdrop-filter: blur(8px);
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 100;
		padding: 20px;
	}

	.score-modal-card {
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 16px;
		padding: 24px;
		max-width: 480px;
		width: 100%;
		box-shadow: 0 16px 40px rgba(0, 0, 0, 0.6);
		display: flex;
		flex-direction: column;
		gap: 16px;
	}

	.modal-card-header {
		display: flex;
		align-items: flex-start;
		justify-content: space-between;
	}

	.modal-tag {
		font-size: 10px;
		font-weight: 700;
		letter-spacing: 1.5px;
		color: #38bdf8;
		text-transform: uppercase;
	}

	.modal-main-title {
		font-size: 18px;
		font-weight: 700;
		color: #f8fafc;
		margin: 2px 0 0;
	}

	.modal-close-btn {
		background: none;
		border: none;
		color: #94a3b8;
		font-size: 24px;
		line-height: 1;
		cursor: pointer;
		padding: 0 4px;
	}

	.modal-close-btn:hover {
		color: #fff;
	}

	/* Responsive tweaks */
	@media (max-width: 1024px) {
		.top-stage-grid {
			grid-template-columns: 1fr;
			height: auto;
		}

		.bottom-studio-dock {
			grid-template-columns: 1fr 1fr;
		}

		.mixer-dock {
			border-left: none;
			border-right: none;
		}
	}

	@media (max-width: 640px) {
		.bottom-studio-dock {
			grid-template-columns: 1fr;
		}

		.studio-main {
			padding: 12px;
		}
	}
</style>

