<script lang="ts">
	import { onMount } from 'svelte';
	import { api, getAuthToken, resolveApiUrl, setAuthToken } from '$lib/api';
	import type {
		AttemptRecord,
		AuthUser,
		ComparisonResponse,
		ReferenceData,
		ScoreData,
		SentenceSegment,
		SessionDetail,
		SessionSummary
	} from '$lib/types';
	import UploadZone from '$lib/components/UploadZone.svelte';
	import Timeline from '$lib/components/Timeline.svelte';
	import Teleprompter from '$lib/components/Teleprompter.svelte';
	import ScoreCard from '$lib/components/ScoreCard.svelte';
	import SessionHistory from '$lib/components/SessionHistory.svelte';
	import AuthModal from '$lib/components/AuthModal.svelte';

	// --- Auth & Session State ---
	let currentUser = $state<AuthUser | null>(null);
	let showAuthModal = $state(false);
	let authModalMode = $state<'login' | 'register'>('login');

	let sessionId = $state<string | null>(null);
	let sessionName = $state<string | null>(null);
	let sessionAttempts = $state<AttemptRecord[]>([]);
	let activeAttemptId = $state<string | null>(null);

	let sessions = $state<SessionSummary[]>([]);
	let historyLoading = $state(false);
	let historyError = $state<string | null>(null);
	let showHistoryDrawer = $state(false);
	let restoringSession = $state(false);

	let masterFile = $state<File | null>(null);
	let masterUrl = $state<string | null>(null);
	let masterUrlIsObject = false;
	let videoUrlIsObject = false;
	let recordedUrlIsObject = false;

	let reference = $state<ReferenceData | null>(null);
	let attemptReference = $state<ReferenceData | null>(null);
	let score = $state<ScoreData | null>(null);
	let showScoreModal = $state(false);
	let showMobileMixer = $state(false);
	let mobileStageTab = $state<'stage' | 'cues'>('stage');
	let showCaptions = $state(true);
	let viewMode = $state<'scroll' | 'snap' | 'prompter'>('scroll');

	let loading = $state(false);
	let error = $state<string | null>(null);
	let step: 'upload' | 'analyzed' | 'done' = $state('upload');

	let audioEl = $state<HTMLAudioElement | null>(null);
	let isPlaying = $state(false);
	let isBuffering = $state(false);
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
	let liveMeterRaf = $state(0);
	let liveAudioContext = $state<AudioContext | null>(null);
	let isStartingRecording = false;

	let audioDevices = $state<MediaDeviceInfo[]>([]);
	let selectedDeviceId = $state<string>('');

	// --- Object URL helpers ---
	function revokeObjectUrl(url: string | null, isObject: boolean) {
		if (url && isObject && url.startsWith('blob:')) {
			URL.revokeObjectURL(url);
		}
	}

	function setMasterObjectUrl(file: File) {
		revokeObjectUrl(masterUrl, masterUrlIsObject);
		masterUrl = URL.createObjectURL(file);
		masterUrlIsObject = true;
	}

	function setMasterRemoteUrl(url: string | null) {
		revokeObjectUrl(masterUrl, masterUrlIsObject);
		masterUrl = url;
		masterUrlIsObject = false;
	}

	function setVideoObjectUrl(file: File) {
		revokeObjectUrl(videoUrl, videoUrlIsObject);
		videoUrl = URL.createObjectURL(file);
		videoUrlIsObject = true;
	}

	function setVideoRemoteUrl(url: string | null) {
		revokeObjectUrl(videoUrl, videoUrlIsObject);
		videoUrl = url;
		videoUrlIsObject = false;
	}

	function setRecordedObjectUrl(blob: Blob) {
		revokeObjectUrl(recordedUrl, recordedUrlIsObject);
		recordedUrl = URL.createObjectURL(blob);
		recordedUrlIsObject = true;
	}

	function setRecordedRemoteUrl(url: string | null) {
		revokeObjectUrl(recordedUrl, recordedUrlIsObject);
		recordedUrl = url;
		recordedUrlIsObject = false;
	}

	function updateUrlSessionParam(id: string | null) {
		if (typeof window === 'undefined') return;
		const url = new URL(window.location.href);
		if (id) {
			url.searchParams.set('session', id);
		} else {
			url.searchParams.delete('session');
		}
		window.history.replaceState({}, '', url.toString());
	}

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

	let activeTrackTitle = $derived(sessionName ?? masterFile?.name ?? 'Untitled Session');

	let timelineFollowMode = $derived<'scroll' | 'snap' | 'none'>(
		isRecording ? 'none' : viewMode === 'snap' ? 'snap' : 'scroll'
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

	// --- Auth & Session History API ---
	function openAuthModal(mode: 'login' | 'register' = 'login') {
		authModalMode = mode;
		showAuthModal = true;
	}

	async function handleAuthenticated(user: AuthUser) {
		currentUser = user;
		showAuthModal = false;
		await fetchSessions();
		if (typeof window !== 'undefined') {
			const params = new URLSearchParams(window.location.search);
			const initialSession = params.get('session');
			if (initialSession && !reference) {
				openSession(initialSession);
			}
		}
	}

	async function logout() {
		try {
			await api.post('/auth/logout');
		} catch (_) {
			// Ignore logout errors
		}
		setAuthToken(null);
		currentUser = null;
		sessions = [];
		sessionId = null;
		sessionAttempts = [];
		activeAttemptId = null;
		historyError = null;
		showHistoryDrawer = false;
	}

	async function fetchSessions() {
		if (!currentUser) {
			sessions = [];
			historyError = null;
			return;
		}
		historyLoading = true;
		historyError = null;
		try {
			const res = await api.get<{ sessions: SessionSummary[] }>('/sessions');
			sessions = res.data.sessions ?? [];
		} catch (e: any) {
			if (e?.response?.status === 401) {
				setAuthToken(null);
				currentUser = null;
				sessions = [];
			} else {
				historyError = e?.response?.data?.detail || e?.message || 'Could not load session history';
			}
		} finally {
			historyLoading = false;
		}
	}

	async function decodeRemoteAttemptAudio(url: string | null, attemptId: string) {
		if (!url) return;
		try {
			const res = await fetch(url);
			if (!res.ok) return;
			const buf = await res.arrayBuffer();
			// Guard against rapid take switching
			if (activeAttemptId !== attemptId || !buf.byteLength) return;
			const ctx = getAttemptAudioContext();
			const decoded = await ctx.decodeAudioData(buf.slice(0));
			if (activeAttemptId === attemptId) {
				attemptAudioBuffer = decoded;
			}
		} catch (e) {
			console.warn('Could not decode saved attempt audio:', e);
		}
	}

	function applyAttemptRecord(attempt: AttemptRecord) {
		pause();
		stopAttemptAudioPlayback();
		attemptAudioBuffer = null;
		recordedBlob = null;
		activeAttemptId = attempt.id;
		score = attempt.score;
		attemptReference = attempt.attempt_reference ?? null;
		const fullAudioUrl = resolveApiUrl(attempt.audio_url);
		setRecordedRemoteUrl(fullAudioUrl);
		if (attempt.sentence_ids && attempt.sentence_ids.length > 0 && reference?.sentences) {
			const validIds = new Set(reference.sentences.map((s) => s.id));
			const filtered = attempt.sentence_ids.filter((id) => validIds.has(id));
			if (filtered.length > 0) {
				selectedSentenceIds = [...new Set(filtered)].sort((a, b) => a - b);
			}
		}
		step = 'done';
		seek(0);
		if (fullAudioUrl) {
			decodeRemoteAttemptAudio(fullAudioUrl, attempt.id);
		}
	}

	async function openSession(id: string) {
		restoringSession = true;
		error = null;
		try {
			if (mediaRecorder && mediaRecorder.state === 'recording') {
				stopRecording();
			}
			stopRecordingSync();
			stopLiveMeter();
			cleanupAudio();

			const res = await api.get<SessionDetail>(`/sessions/${id}`);
			const detail = res.data;

			masterFile = null;
			sessionId = detail.id;
			sessionName = detail.filename;
			isVideo = detail.is_video;

			const mediaFullUrl = resolveApiUrl(detail.media_url);
			setMasterRemoteUrl(mediaFullUrl);
			setVideoRemoteUrl(detail.is_video ? mediaFullUrl : null);

			reference = detail.reference;
			sessionAttempts = detail.attempts ?? [];
			showScoreModal = false;
			showHistoryDrawer = false;
			showMobileMixer = false;
			recordedBlob = null;
			activeAttemptId = null;

			const defaultSentence = detail.reference?.sentences?.[0];
			selectedSentenceIds = defaultSentence ? [defaultSentence.id] : [];

			if (mediaFullUrl && !detail.is_video) {
				setupAudio(mediaFullUrl);
			} else {
				cleanupAudio();
			}

			const latestAttempt = sessionAttempts[0];
			if (latestAttempt) {
				applyAttemptRecord(latestAttempt);
			} else {
				score = null;
				attemptReference = null;
				setRecordedRemoteUrl(null);
				step = 'analyzed';
				currentTime = 0;
			}

			updateUrlSessionParam(detail.id);
		} catch (e: any) {
			error = e?.response?.data?.detail || e?.message || 'Failed to open session';
		} finally {
			restoringSession = false;
		}
	}

	async function deleteSession(id: string) {
		try {
			await api.delete(`/sessions/${id}`);
			sessions = sessions.filter((s) => s.id !== id);
			if (sessionId === id) {
				resetAll();
			}
		} catch (e: any) {
			historyError = e?.response?.data?.detail || e?.message || 'Failed to delete session';
		}
	}

	async function initAuthAndSessions() {
		const token = getAuthToken();
		if (token) {
			try {
				const res = await api.get<{ user: AuthUser }>('/auth/me');
				currentUser = res.data.user;
				await fetchSessions();
				const params = new URLSearchParams(window.location.search);
				const initialSession = params.get('session');
				if (initialSession) {
					openSession(initialSession);
				}
				return;
			} catch (_) {
				setAuthToken(null);
				currentUser = null;
			}
		}
		// Prompt login gently if trying to open a shared ?session= link while signed out
		const params = new URLSearchParams(window.location.search);
		if (params.get('session')) {
			openAuthModal('login');
		}
	}

	onMount(() => {
		try {
			const savedCaptions = window.localStorage.getItem('abhyas_show_captions');
			if (savedCaptions === 'false') showCaptions = false;
		} catch (_) {}
		initAuthAndSessions();
		refreshMicrophonesPassive();

		return () => {
			if (mediaRecorder && mediaRecorder.state === 'recording') {
				mediaRecorder.stop();
			}
			stopRecordingSync();
			stopLiveMeter();
			cleanupAudio();
			revokeObjectUrl(masterUrl, masterUrlIsObject);
			revokeObjectUrl(videoUrl, videoUrlIsObject);
			revokeObjectUrl(recordedUrl, recordedUrlIsObject);
		};
	});

	// --- Helper Functions ---
	function formatTimecode(sec: number): string {
		const safe = Math.max(0, Number.isFinite(sec) ? sec : 0);
		const mins = Math.floor(safe / 60);
		const secs = Math.floor(safe % 60);
		const tenths = Math.floor((safe % 1) * 10);
		return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}.${tenths}`;
	}

	function formatAttemptTime(iso: string): string {
		const d = new Date(iso);
		if (Number.isNaN(d.getTime())) return '';
		return d.toLocaleString(undefined, {
			month: 'short',
			day: 'numeric',
			hour: '2-digit',
			minute: '2-digit'
		});
	}

	function getRecorderOptions(): MediaRecorderOptions {
		if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
			return {};
		}
		const preferredTypes = [
			'audio/webm;codecs=opus',
			'audio/ogg;codecs=opus',
			'audio/mp4;codecs=mp4a.40.2',
			'audio/mp4',
			'audio/webm',
		];
		const mimeType = preferredTypes.find((type) => {
			try {
				return MediaRecorder.isTypeSupported(type);
			} catch {
				return false;
			}
		});
		return {
			...(mimeType ? { mimeType } : {}),
			audioBitsPerSecond: 128000,
		};
	}

	function getRecordedExtension(mimeType: string): string {
		const lower = (mimeType || '').toLowerCase();
		if (lower.includes('mp4') || lower.includes('m4a') || lower.includes('aac')) return 'm4a';
		if (lower.includes('webm')) return 'webm';
		if (lower.includes('ogg') || lower.includes('opus')) return 'ogg';
		return 'webm';
	}

	function getPeakLevel(buffer: AudioBuffer): number {
		let peak = 0;
		for (let channel = 0; channel < buffer.numberOfChannels; channel++) {
			const data = buffer.getChannelData(channel);
			for (let i = 0; i < data.length; i++) {
				const value = Math.abs(data[i]);
				if (value > peak) peak = value;
			}
		}
		return peak;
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
		activeAttemptId = null;
		setRecordedRemoteUrl(null);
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
		sessionId = null;
		sessionName = file.name;
		sessionAttempts = [];
		activeAttemptId = null;
		masterFile = file;
		setMasterObjectUrl(file);
		const videoTypes = ['video/mp4', 'video/webm', 'video/quicktime', 'video/x-msvideo', 'video/x-matroska'];
		isVideo = videoTypes.includes(file.type) || /\.(mp4|webm|mov|avi|mkv)$/i.test(file.name);
		if (isVideo) {
			setVideoObjectUrl(file);
		} else {
			setVideoRemoteUrl(null);
		}
		reference = null;
		attemptReference = null;
		score = null;
		recordedBlob = null;
		setRecordedRemoteUrl(null);
		error = null;
		step = 'upload';
		updateUrlSessionParam(null);
		cleanupAudio();
	}

	// --- Attempt Web Audio Engine for Sample-Accurate Sync ---
	let attemptAudioContext: AudioContext | null = null;
	let attemptAudioBuffer = $state<AudioBuffer | null>(null);
	let attemptSourceNode: AudioBufferSourceNode | null = null;
	let attemptGainNode: GainNode | null = null;

	function getAttemptAudioContext(): AudioContext {
		if (!attemptAudioContext || attemptAudioContext.state === 'closed') {
			const AudioContextCtor =
				window.AudioContext ||
				(window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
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

	function toggleCaptions() {
		showCaptions = !showCaptions;
		try {
			window.localStorage.setItem('abhyas_show_captions', String(showCaptions));
		} catch (_) {}
	}

	function getMasterEl(): HTMLMediaElement | null {
		if (isVideo && videoUrl && videoEl) return videoEl;
		return audioEl;
	}

	function handleMasterEnded() {
		if (isRecording) {
			stopRecording();
		}
		isPlaying = false;
		currentTime = getPlaybackDuration();
		if (rafId) {
			cancelAnimationFrame(rafId);
			rafId = 0;
		}
	}

	function handleMasterError(el: HTMLMediaElement | null) {
		const msg = el?.error?.message || 'Master media failed to load or decode.';
		if (isRecording) {
			stopRecording();
		} else {
			pause();
		}
		error = msg;
	}

	function handleMasterUnexpectedPause(el: HTMLMediaElement | null) {
		if (!el || el.ended) return;
		if (isPlaying && !isRecording) return;
	}

	function cleanupAudio() {
		if (recordingStopTimer) {
			clearTimeout(recordingStopTimer);
			recordingStopTimer = null;
		}
		stopAttemptAudioPlayback();
		if (attemptAudioContext) {
			attemptAudioContext.close().catch(() => {});
			attemptAudioContext = null;
			attemptGainNode = null;
		}
		attemptAudioBuffer = null;
		if (audioEl) {
			audioEl.pause();
			audioEl.onended = null;
			audioEl.onerror = null;
			audioEl.onpause = null;
			audioEl.src = '';
		}
		if (videoEl) {
			videoEl.pause();
		}
		if (attemptAudioEl) {
			attemptAudioEl.pause();
		}
		if (rafId) cancelAnimationFrame(rafId);
		rafId = 0;
		audioEl = null;
		isPlaying = false;
		currentTime = 0;
	}

	function setupAudio(url: string) {
		cleanupAudio();
		const el = new Audio(url);
		el.preload = 'auto';
		el.setAttribute('playsinline', '');
		el.volume = masterVolume;
		el.muted = masterMuted;
		el.onended = handleMasterEnded;
		el.onerror = () => handleMasterError(el);
		el.onpause = () => handleMasterUnexpectedPause(el);
		el.onwaiting = () => (isBuffering = true);
		el.onplaying = () => (isBuffering = false);
		el.oncanplay = () => (isBuffering = false);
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
		const loopStart = performance.now();
		let pausedTicks = 0;
		function tick() {
			const media = getMasterEl();
			if (!media || !isPlaying) {
				rafId = 0;
				return;
			}
			const duration = getPlaybackDuration();
			if (!media.seeking) {
				const nextTime = Math.max(0, media.currentTime - practiceRange.start);
				const pastStartup = performance.now() - loopStart > 250;
				if (
					pastStartup &&
					duration > 0.1 &&
					(nextTime >= duration || media.currentTime >= practiceRange.start + duration)
				) {
					pause();
					seek(duration);
					if (isRecording) stopRecording();
					return;
				}
				currentTime = Math.min(duration, nextTime);
				if (
					attemptAudioEl &&
					!attemptAudioBuffer &&
					recordedUrl &&
					!isRecording &&
					!attemptAudioEl.seeking &&
					Number.isFinite(attemptAudioEl.duration) &&
					Math.abs(attemptAudioEl.currentTime - currentTime) > 0.6
				) {
					try {
						attemptAudioEl.currentTime = currentTime;
					} catch (_) {}
				}
				if (pastStartup && media.paused && !media.ended) {
					// Don't stop on a single frame: a network stall or OS interruption
					// can leave the element paused for a moment. Retry, then give up.
					pausedTicks += 1;
					if (pausedTicks === 2) media.play().catch(() => {});
					if (pausedTicks > 60) {
						if (isRecording) stopRecording();
						else pause();
						return;
					}
				} else {
					pausedTicks = 0;
				}
			}
			if (isPlaying) {
				rafId = requestAnimationFrame(tick);
			}
		}
		rafId = requestAnimationFrame(tick);
	}

	function waitForSeekReady(el: HTMLMediaElement, targetTime: number, timeoutMs = 800): Promise<void> {
		return new Promise((resolve) => {
			if (Math.abs(el.currentTime - targetTime) < 0.08 && !el.seeking && el.readyState >= 2) {
				resolve();
				return;
			}
			let done = false;
			const finish = () => {
				if (done) return;
				done = true;
				el.removeEventListener('seeked', finish);
				el.removeEventListener('canplay', finish);
				clearTimeout(timer);
				resolve();
			};
			el.addEventListener('seeked', finish, { once: true });
			el.addEventListener('canplay', finish, { once: true });
			const timer = window.setTimeout(finish, timeoutMs);
		});
	}

	async function play() {
		const media = getMasterEl();
		if (!media) return;
		const duration = getPlaybackDuration();
		if (
			currentTime >= duration ||
			media.currentTime < practiceRange.start - 0.08 ||
			media.currentTime >= practiceRange.start + duration - 0.08
		) {
			seek(0);
			await waitForSeekReady(media, practiceRange.start, 600);
		}
		media.volume = masterVolume;
		media.muted = masterMuted;

		// Show the playing state right away and don't await play(): over a slow
		// network the promise can stay pending for seconds, so the first click
		// looked like a no-op and a second click was needed.
		isPlaying = true;
		startPlaybackLoop();
		media.play().catch((e: any) => {
			if (e?.name === 'AbortError') return; // interrupted by pause()
			isPlaying = false;
			if (rafId) {
				cancelAnimationFrame(rafId);
				rafId = 0;
			}
			error =
				e?.name === 'NotAllowedError'
					? 'Playback was blocked by the browser. Tap Play again.'
					: `Playback failed: ${e?.message || e}`;
		});

		if (recordedUrl && !isRecording && attemptAudioBuffer) {
			const ctx = getAttemptAudioContext();
			if (ctx.state === 'suspended') {
				ctx.resume().catch(() => {});
			}
			startAttemptAudioPlayback(Math.max(0, media.currentTime - practiceRange.start));
		} else if (attemptAudioEl && recordedUrl && !isRecording) {
			attemptAudioEl.volume = attemptVolume;
			attemptAudioEl.muted = attemptMuted || !recordedUrl;
			if (Number.isFinite(attemptAudioEl.duration)) {
				try {
					attemptAudioEl.currentTime = Math.max(0, media.currentTime - practiceRange.start);
				} catch (_) {}
			}
			attemptAudioEl.play().catch(() => {});
		}
	}

	function pause() {
		if (audioEl) audioEl.pause();
		if (videoEl) videoEl.pause();
		stopAttemptAudioPlayback();
		if (attemptAudioEl) attemptAudioEl.pause();
		isPlaying = false;
		isBuffering = false;
		if (rafId) {
			cancelAnimationFrame(rafId);
			rafId = 0;
		}
	}

	function seek(t: number) {
		const duration = getPlaybackDuration();
		const nextTime = Math.max(0, Math.min(duration, t));
		currentTime = nextTime;
		const media = getMasterEl();
		if (media) {
			try {
				media.currentTime = practiceRange.start + nextTime;
			} catch (_) {}
		}
		if (attemptAudioEl && recordedUrl) {
			try {
				attemptAudioEl.currentTime = nextTime;
			} catch (_) {}
		}
		if (isPlaying && attemptAudioBuffer && recordedUrl && !isRecording) {
			startAttemptAudioPlayback(nextTime);
		}
	}

	function stopRecordingSync() {
		// No longer needed when videoEl acts as the single master media player
	}

	function toggleMasterMute() {
		masterMuted = !masterMuted;
		const media = getMasterEl();
		if (media) media.muted = masterMuted;
	}

	function setMasterVolume(value: number) {
		masterVolume = Math.max(0, Math.min(1, value));
		const media = getMasterEl();
		if (media) {
			media.volume = masterVolume;
			if (masterVolume > 0 && masterMuted) {
				masterMuted = false;
				media.muted = false;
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
			const res = await api.post<ReferenceData>('/shadow/analyze-master', formData, {
				headers: { 'Content-Type': 'multipart/form-data' },
				timeout: 120000,
			});
			reference = res.data;
			sessionId = res.data.session_id ?? null;
			sessionName = res.data.filename ?? masterFile.name;
			sessionAttempts = [];
			activeAttemptId = null;
			selectedSentenceIds = res.data.sentences?.[0] ? [res.data.sentences[0].id] : [];
			attemptReference = null;
			step = 'analyzed';
			if (!isVideo && masterUrl) {
				setupAudio(masterUrl);
			} else {
				cleanupAudio();
			}
			currentTime = 0;
			if (sessionId) {
				updateUrlSessionParam(sessionId);
				fetchSessions();
			}
		} catch (e: any) {
			error = e?.response?.data?.detail || e?.message || 'Analysis failed';
		} finally {
			loading = false;
		}
	}

	async function refreshMicrophonesPassive() {
		if (typeof navigator === 'undefined' || !navigator.mediaDevices?.enumerateDevices) return;
		try {
			const devices = await navigator.mediaDevices.enumerateDevices();
			audioDevices = devices.filter((device) => device.kind === 'audioinput');
			if (
				audioDevices.length > 0 &&
				(!selectedDeviceId || !audioDevices.some((d) => d.deviceId === selectedDeviceId))
			) {
				selectedDeviceId = audioDevices[0].deviceId;
			}
		} catch (_) {
			// Ignore passive enumeration failures
		}
	}

	async function getMicStream(): Promise<MediaStream> {
		if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
			throw new Error(
				'Microphone requires HTTPS or localhost on mobile browsers. Open this page via HTTPS (e.g. Tailscale HTTPS) to record.'
			);
		}
		const idealConstraints: MediaTrackConstraints = {
			echoCancellation: true,
			noiseSuppression: true,
			autoGainControl: true,
		};
		if (selectedDeviceId) {
			idealConstraints.deviceId = { ideal: selectedDeviceId };
		}
		try {
			return await navigator.mediaDevices.getUserMedia({ audio: idealConstraints });
		} catch (e: any) {
			if (e?.name === 'OverconstrainedError' || e?.name === 'NotFoundError') {
				return await navigator.mediaDevices.getUserMedia({ audio: true });
			}
			throw e;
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
	}

	function startLiveMeter(stream: MediaStream) {
		stopLiveMeter();
		const AudioContextCtor =
			window.AudioContext ||
			(window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
		if (!AudioContextCtor) return;

		const context = new AudioContextCtor();
		if (context.state === 'suspended') {
			context.resume().catch(() => {});
		}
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
			liveMicLevel = Math.min(1, Math.sqrt(sum / buffer.length) * 3.5);
			liveMeterRaf = requestAnimationFrame(tick);
		}

		liveMeterRaf = requestAnimationFrame(tick);
	}

	async function startRecording() {
		if (!activeReference || isStartingRecording) return;
		isStartingRecording = true;
		let stream: MediaStream | null = null;
		let recorder: MediaRecorder | null = null;
		try {
			error = null;
			showMobileMixer = false;
			pause();

			setRecordedRemoteUrl(null);
			recordedBlob = null;
			activeAttemptId = null;
			attemptAudioBuffer = null;
			score = null;
			attemptReference = null;

			stream = await getMicStream();
			refreshMicrophonesPassive();
			startLiveMeter(stream);

			if (typeof MediaRecorder === 'undefined') {
				throw new Error('Audio recording is not supported in this browser.');
			}

			const recorderOptions = getRecorderOptions();
			try {
				recorder = Object.keys(recorderOptions).length > 0
					? new MediaRecorder(stream, recorderOptions)
					: new MediaRecorder(stream);
			} catch (_) {
				recorder = new MediaRecorder(stream);
			}
			const activeStream = stream;
			const activeRecorder = recorder;
			const chunks: BlobPart[] = [];
			recorder.ondataavailable = (e) => {
				if (e.data.size > 0) chunks.push(e.data);
			};
			recorder.onerror = (event: any) => {
				error = event?.error?.message || 'Microphone recorder encountered an error.';
				stopRecording();
			};
			recorder.onstop = async () => {
				const finalType = activeRecorder.mimeType || recorderOptions.mimeType || 'audio/webm';
				if (chunks.length > 0) {
					const blob = new Blob(chunks, { type: finalType });
					recordedBlob = blob;
					setRecordedObjectUrl(blob);
					try {
						const arrayBuffer = await blob.arrayBuffer();
						const ctx = getAttemptAudioContext();
						attemptAudioBuffer = await ctx.decodeAudioData(arrayBuffer.slice(0));
					} catch (decodeErr) {
						console.warn('Could not decode attempt audio buffer, falling back to audio element:', decodeErr);
					}
					if (attemptAudioBuffer) {
						const peak = getPeakLevel(attemptAudioBuffer);
						if (peak < 0.01) {
							error = `Your recording is almost silent (peak ${(peak * 100).toFixed(1)}%). Check the selected microphone, the OS input level, and that a Bluetooth headset is not stuck in call mode.`;
						}
					}
				}
				activeStream.getTracks().forEach((t) => t.stop());
				if (recordingStopTimer) {
					clearTimeout(recordingStopTimer);
					recordingStopTimer = null;
				}
				stopLiveMeter();
				isRecording = false;
			};

			const media = getMasterEl();
			mediaRecorder = recorder;
			isRecording = true;
			seek(0);
			if (media) {
				await waitForSeekReady(media, practiceRange.start, 800);
			}
			recorder.start(200);
			await play();
			recordingStopTimer = window.setTimeout(() => {
				const currentMedia = getMasterEl();
				if (activeRecorder.state === 'recording' && (!currentMedia || !currentMedia.ended)) {
					stopRecording();
				}
			}, (activeReference.duration + 1.5) * 1000);
		} catch (e: any) {
			isRecording = false;
			pause();
			stopLiveMeter();
			error =
				e?.name === 'NotAllowedError'
					? 'Microphone access denied. Allow mic permission in your browser settings.'
					: e?.message || 'Recording failed';
			if (recorder?.state === 'recording') recorder.stop();
			stream?.getTracks().forEach((t) => t.stop());
		} finally {
			isStartingRecording = false;
		}
	}

	function stopRecording() {
		if (recordingStopTimer) {
			clearTimeout(recordingStopTimer);
			recordingStopTimer = null;
		}
		if (mediaRecorder && mediaRecorder.state === 'recording') {
			mediaRecorder.stop();
		}
		stopRecordingSync();
		pause();
		stopLiveMeter();
		isRecording = false;
	}

	async function compare() {
		if ((!masterFile && !sessionId) || !recordedBlob || !activeReference) return;
		loading = true;
		error = null;
		try {
			const formData = new FormData();
			if (sessionId) {
				formData.append('session_id', sessionId);
				formData.append('sentence_ids', JSON.stringify(selectedSentenceIds));
			} else if (masterFile) {
				formData.append('master_audio', masterFile);
			}
			formData.append('master_start', String(practiceRange.start));
			formData.append('master_end', String(practiceRange.end));
			const ext = getRecordedExtension(recordedBlob.type);
			formData.append('user_audio', recordedBlob, `recording.${ext}`);
			const res = await api.post<ComparisonResponse>('/shadow/compare-attempt', formData, {
				headers: { 'Content-Type': 'multipart/form-data' },
				timeout: 120000,
			});
			const data = res.data;
			score = {
				overall: data.overall,
				timing: data.timing,
				pitch: data.pitch,
				rhythm: data.rhythm,
				pacing: data.pacing,
			};
			attemptReference = data.attempt ?? null;
			if (data.attempt_record) {
				sessionAttempts = [data.attempt_record, ...sessionAttempts];
				activeAttemptId = data.attempt_record.id;
				fetchSessions();
			}
			seek(0);
			step = 'done';
			showScoreModal = true;
		} catch (e: any) {
			const detail = e?.response?.data?.detail;
			error =
				typeof detail === 'string'
					? detail
					: detail?.error || e?.message || 'Comparison failed';
		} finally {
			loading = false;
		}
	}

	function resetAll() {
		if (mediaRecorder && mediaRecorder.state === 'recording') mediaRecorder.stop();
		revokeObjectUrl(masterUrl, masterUrlIsObject);
		revokeObjectUrl(videoUrl, videoUrlIsObject);
		revokeObjectUrl(recordedUrl, recordedUrlIsObject);
		stopRecordingSync();
		stopLiveMeter();
		cleanupAudio();
		masterFile = null;
		masterUrl = null;
		masterUrlIsObject = false;
		videoUrl = null;
		videoUrlIsObject = false;
		recordedUrl = null;
		recordedUrlIsObject = false;
		sessionId = null;
		sessionName = null;
		sessionAttempts = [];
		activeAttemptId = null;
		isVideo = false;
		reference = null;
		attemptReference = null;
		score = null;
		recordedBlob = null;
		error = null;
		showScoreModal = false;
		showMobileMixer = false;
		step = 'upload';
		updateUrlSessionParam(null);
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
						STANDBY
					{/if}
				</span>
			</div>
		</div>

		{#if reference}
			<div class="navbar-center">
				<div class="session-pill">
					<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2">
						<path d="M9 18V5l12-2v13" />
						<circle cx="6" cy="18" r="3" />
						<circle cx="18" cy="16" r="3" />
					</svg>
					<span class="session-filename">{activeTrackTitle}</span>
					<span class="session-dur">({reference.duration.toFixed(1)}s)</span>
				</div>
			</div>
		{/if}

		<div class="navbar-right">
			{#if currentUser}
				<button
					type="button"
					class="nav-btn-secondary nav-user-btn"
					onclick={() => {
						showHistoryDrawer = true;
						fetchSessions();
					}}
					title={`Signed in as ${currentUser.username}`}
				>
					<span class="user-avatar">{currentUser.username.slice(0, 1).toUpperCase()}</span>
					<span class="nav-btn-label">{currentUser.username}</span>
				</button>
			{:else}
				<button
					type="button"
					class="nav-btn-primary"
					onclick={() => openAuthModal('login')}
				>
					Login
				</button>
			{/if}

			<button
				type="button"
				class="nav-btn-secondary"
				onclick={() => {
					if (!currentUser) {
						openAuthModal('login');
						return;
					}
					showHistoryDrawer = true;
					fetchSessions();
				}}
				title="Open session history"
				aria-label="Session history"
			>
				<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
					<circle cx="12" cy="12" r="9" />
					<polyline points="12 7 12 12 15 15" />
				</svg>
				<span class="nav-btn-label">History</span>
				{#if sessions.length > 0}
					<span class="nav-badge">{sessions.length}</span>
				{/if}
			</button>

			{#if masterFile || reference}
				<button
					type="button"
					class="nav-btn-secondary"
					onclick={resetAll}
					title="Reset session and load new audio/video"
					aria-label="New session"
				>
					<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
						<path d="M12 5v14M5 12h14" />
					</svg>
					<span class="nav-btn-label">New</span>
				</button>
			{/if}
		</div>
	</header>

	<!-- Compact active session bar on mobile -->
	{#if reference}
		<div class="mobile-session-bar">
			<div class="mobile-session-info">
				<span class="mobile-session-name">{activeTrackTitle}</span>
				<span class="mobile-session-dur">{reference.duration.toFixed(1)}s</span>
			</div>
			{#if sessionAttempts.length > 0}
				<button
					type="button"
					class="mobile-takes-btn"
					onclick={() => (showScoreModal = true)}
				>
					{sessionAttempts.length} {sessionAttempts.length === 1 ? 'take' : 'takes'}
				</button>
			{/if}
		</div>
	{/if}

	{#if error}
		<div class="studio-error-banner" role="alert">
			<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
				<circle cx="12" cy="12" r="10" />
				<line x1="12" y1="8" x2="12" y2="12" />
				<line x1="12" y1="16" x2="12.01" y2="16" />
			</svg>
			<span>{error}</span>
			<button type="button" class="dismiss-btn" onclick={() => (error = null)} aria-label="Dismiss error">×</button>
		</div>
	{/if}

	<main class="studio-main" class:in-studio={!!reference}>
		{#if restoringSession}
			<div class="upload-stage-container">
				<div class="upload-card restoring-card">
					<span class="spinner-large"></span>
					<p class="restoring-text">Loading saved session...</p>
				</div>
			</div>
		{:else if !reference}
			<!-- Upload / Session Initialization View -->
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
							<button type="button" class="change-file-btn" onclick={resetAll}>Change</button>
						</div>

						<div class="analyze-action-row">
							<button type="button" class="btn-analyze-large" onclick={analyze} disabled={loading}>
								{#if loading}
									<span class="spinner"></span>
									<span>Extracting Phonemes &amp; Pitch...</span>
								{:else}
									<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
										<polygon points="5 3 19 12 5 21 5 3" />
									</svg>
									<span>Analyze &amp; Launch Studio</span>
								{/if}
							</button>
						</div>
					{/if}

					{#if currentUser}
						{#if sessions.length > 0 || historyLoading}
							<div class="inline-history-section">
								<SessionHistory
									{sessions}
									activeSessionId={sessionId}
									loading={historyLoading}
									error={historyError}
									onSelect={openSession}
									onDelete={deleteSession}
									onRefresh={fetchSessions}
									compact={true}
								/>
							</div>
						{/if}
					{:else}
						<div class="inline-auth-prompt">
							<p>Sign in with a username &amp; password to save sessions and reopen them from any device.</p>
							<button type="button" class="inline-auth-btn" onclick={() => openAuthModal('login')}>
								Login / Create Account
							</button>
						</div>
					{/if}
				</div>
			</div>
		{:else}
			<!-- 3-TIER PROFESSIONAL DAW WORKSPACE -->
			<div class="daw-workspace">
				<!-- Mobile Stage Tab Switcher (hidden on desktop) -->
				<div class="mobile-stage-tabs" role="tablist" aria-label="Stage view switcher">
					<button
						type="button"
						class="mobile-tab-btn"
						class:active={mobileStageTab === 'stage'}
						role="tab"
						aria-selected={mobileStageTab === 'stage'}
						onclick={() => (mobileStageTab = 'stage')}
					>
						<span class="tab-dot blue"></span>
						<span>{isVideo ? 'Master Video' : 'Master Audio'}</span>
					</button>
					<button
						type="button"
						class="mobile-tab-btn"
						class:active={mobileStageTab === 'cues'}
						role="tab"
						aria-selected={mobileStageTab === 'cues'}
						onclick={() => (mobileStageTab = 'cues')}
					>
						<span class="tab-dot orange"></span>
						<span>Dialogue Cues</span>
						<span class="tab-count">{sentences.length}</span>
					</button>
				</div>

				<!-- TIER 1: TOP STAGE (2-COLUMN GRID, ~48% HEIGHT ON DESKTOP) -->
				<section class="top-stage-grid">
					<!-- LEFT: Stage / Master Video Preview & Floating Karaoke Subtitle -->
					<div class="stage-panel master-stage" class:mobile-hidden={mobileStageTab !== 'stage'}>
						<div class="panel-header stage-header">
							<div class="panel-tag">
								<span class="tag-accent-bar blue"></span>
								<span>{isVideo ? 'MASTER VIDEO' : 'MASTER AUDIO BOOTH'}</span>
							</div>
							<div class="stage-header-actions">
								<button
									type="button"
									class="btn-caption-toggle"
									class:active={showCaptions}
									onclick={toggleCaptions}
									aria-pressed={showCaptions}
									title={showCaptions ? 'Hide captions' : 'Show captions'}
								>
									<span>CC</span>
								</button>
								<div class="stage-timecode">
									{isBuffering && isPlaying ? 'Buffering…' : formatTimecode(currentTime)} / {formatTimecode(getPlaybackDuration())}
								</div>
							</div>
						</div>

						<div class="stage-display-viewport" class:is-video={isVideo && !!videoUrl}>
							{#if isVideo && videoUrl}
								<video
									class="master-video-el"
									src={videoUrl}
									preload="auto"
									playsinline
									muted={masterMuted}
									bind:this={videoEl}
									onended={handleMasterEnded}
									onerror={() => handleMasterError(videoEl)}
									onwaiting={() => (isBuffering = true)}
									onplaying={() => (isBuffering = false)}
									oncanplay={() => (isBuffering = false)}
								></video>
							{:else}
								<!-- DAW Audio Booth Stage Visualizer -->
								<div class="audio-booth-stage">
									<div class="booth-soundwave-graphic">
										<div class="soundwave-core" class:active={isPlaying || isRecording}>
											<span class="pulse-ring r1"></span>
											<span class="pulse-ring r2"></span>
											<span class="pulse-ring r3"></span>
											<div class="mic-glyph" class:recording={isRecording}>
												<svg
													width="28"
													height="28"
													viewBox="0 0 24 24"
													fill="none"
													stroke={isRecording ? '#ef4444' : '#38bdf8'}
													stroke-width="2"
												>
													<path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" />
													<path d="M19 10v2a7 7 0 0 1-14 0v-2" />
													<line x1="12" y1="19" x2="12" y2="23" />
													<line x1="8" y1="23" x2="16" y2="23" />
												</svg>
											</div>
										</div>
									</div>
									<div class="audio-booth-title">{activeTrackTitle}</div>
								</div>
							{/if}

							<!-- Floating Real-Time Karaoke Subtitle Overlay -->
							{#if showCaptions && (currentSentenceWords.length > 0 || activeSentenceText)}
								<div
									class="karaoke-subtitle-overlay"
									class:audio-flow={!isVideo || !videoUrl}
									aria-live="polite"
								>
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
							{/if}
						</div>

						<!-- Hidden Attempt Audio Element -->
						<audio
							src={recordedUrl || undefined}
							playsinline
							preload="auto"
							bind:this={attemptAudioEl}
						></audio>
					</div>

					<!-- RIGHT: Dialogue Segments Panel (Cue Cards) -->
					<div class="stage-panel dialogue-panel" class:mobile-hidden={mobileStageTab !== 'cues'}>
						<div class="panel-header dialogue-header">
							<div class="panel-tag">
								<span class="tag-accent-bar orange"></span>
								<span>DIALOGUE CUES</span>
								<span class="count-pill">{sentences.length}</span>
							</div>

							<button
								type="button"
								class="btn-select-all"
								onclick={toggleSelectAll}
								title="Select all segments or isolate single"
							>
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
								<span>{isAllSelected ? 'Single' : 'All'}</span>
							</button>
						</div>

						<!-- Unified Scrolling List of Cue Cards -->
						<div class="cue-cards-scroller" role="list" aria-label="Dialogue segments list">
							{#each sentences as sentence}
								{@const isSelected = selectedSentenceIds.includes(sentence.id)}
								{@const isIsolated = selectedSentenceIds.length === 1 && selectedSentenceIds[0] === sentence.id}
								{@const currentAbsoluteTime = practiceRange.start + currentTime}
								{@const isSpeaking =
									isPlaying && currentAbsoluteTime >= sentence.start && currentAbsoluteTime <= sentence.end}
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
										<label class="cue-checkbox-cell" onclick={(e) => e.stopPropagation()}>
											<input
												type="checkbox"
												id={`cue-${sentence.id}`}
												class="cue-custom-checkbox"
												checked={isSelected}
												onchange={() => toggleSentence(sentence)}
											/>
										</label>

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
						<div class="view-mode-switch" role="group" aria-label="Timeline view mode">
							<button
								type="button"
								class:active={viewMode === 'scroll'}
								onclick={() => (viewMode = 'scroll')}
								title="Continuous scroll: playhead stays centered"
							>
								Scroll
							</button>
							<button
								type="button"
								class:active={viewMode === 'snap'}
								onclick={() => (viewMode = 'snap')}
								title="Page snap: view jumps only when the playhead leaves the middle band"
							>
								Snap
							</button>
							<button
								type="button"
								class:active={viewMode === 'prompter'}
								onclick={() => (viewMode = 'prompter')}
								title="Static teleprompter: big current word, no movement"
							>
								Prompter
							</button>
						</div>

						{#if viewMode === 'prompter'}
							<Teleprompter reference={activeReference} {currentTime} {liveMicLevel} />
						{:else}
							<Timeline
								reference={activeReference}
								comparisonReference={attemptReference}
								{currentTime}
								{isPlaying}
								followMode={timelineFollowMode}
								onSeek={seek}
								onPlay={play}
								onPause={pause}
							/>
						{/if}
					{/if}
				</section>

				<!-- TIER 3: BOTTOM STUDIO DOCK (STICKY ON MOBILE) -->
				<footer class="bottom-studio-dock" class:mobile-expanded={showMobileMixer} class:is-recording={isRecording}>
					<!-- Live mobile recording strip -->
					{#if isRecording}
						<div class="mobile-rec-strip" aria-hidden="true">
							<div
								class="mobile-rec-level"
								style="width: {Math.max(4, Math.round(liveMicLevel * 100))}%;"
							></div>
						</div>
					{/if}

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
								disabled={isRecording}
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
									<span>Scoring...</span>
								{:else}
									<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
										<path d="M12 2v20M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6" />
									</svg>
									<span>Compare</span>
								{/if}
							</button>
						{/if}

						<!-- Mobile-only score chip + mixer drawer toggle -->
						<div class="mobile-dock-right">
							{#if score && !recordedBlob}
								{@const overall = Math.round(score.overall)}
								<button
									type="button"
									class="mobile-score-chip"
									class:excellent={overall >= 80}
									class:good={overall >= 60 && overall < 80}
									class:poor={overall < 60}
									onclick={() => (showScoreModal = true)}
									aria-label="View score"
								>
									{overall}%
								</button>
							{/if}

							<button
								type="button"
								class="btn-mobile-mixer-toggle"
								class:active={showMobileMixer}
								onclick={() => (showMobileMixer = !showMobileMixer)}
								aria-label="Toggle mixer and microphone controls"
								aria-expanded={showMobileMixer}
							>
								<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
									<line x1="4" y1="21" x2="4" y2="14" />
									<line x1="4" y1="10" x2="4" y2="3" />
									<line x1="12" y1="21" x2="12" y2="12" />
									<line x1="12" y1="8" x2="12" y2="3" />
									<line x1="20" y1="21" x2="20" y2="16" />
									<line x1="20" y1="12" x2="20" y2="3" />
									<line x1="1" y1="14" x2="7" y2="14" />
									<line x1="9" y1="8" x2="15" y2="8" />
									<line x1="17" y1="16" x2="23" y2="16" />
								</svg>
							</button>
						</div>
					</div>

					<!-- Collapsible secondary controls on mobile -->
					<div class="dock-secondary-controls">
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
					</div>
				</footer>

				<!-- Detailed Score Modal & Take History -->
				{#if showScoreModal && (score || sessionAttempts.length > 0)}
					<!-- svelte-ignore a11y_click_events_have_key_events -->
					<!-- svelte-ignore a11y_no_static_element_interactions -->
					<div class="score-modal-backdrop" onclick={() => (showScoreModal = false)}>
						<div class="score-modal-card" onclick={(e) => e.stopPropagation()}>
							<div class="modal-card-header">
								<div class="modal-title-group">
									<span class="modal-tag">VOCAL ANALYSIS REPORT</span>
									<h3 class="modal-main-title">Acoustic Evaluation</h3>
								</div>
								<button type="button" class="modal-close-btn" onclick={() => (showScoreModal = false)} aria-label="Close">×</button>
							</div>
							{#if score}
								<ScoreCard {score} />
							{/if}

							{#if sessionAttempts.length > 0}
								<div class="attempt-history-box">
									<div class="attempt-history-title">
										<span>SAVED TAKES</span>
										<span class="count-pill">{sessionAttempts.length}</span>
									</div>
									<div class="attempt-history-list">
										{#each sessionAttempts as att, idx (att.id)}
											{@const pct = Math.round(att.score.overall)}
											{@const isCurrent = att.id === activeAttemptId}
											<button
												type="button"
												class="attempt-history-row"
												class:active={isCurrent}
												onclick={() => {
													applyAttemptRecord(att);
													showScoreModal = false;
												}}
											>
												<span class="att-index">#{sessionAttempts.length - idx}</span>
												<span class="att-time">{formatAttemptTime(att.created_at)}</span>
												<span
													class="att-score"
													class:excellent={pct >= 80}
													class:good={pct >= 60 && pct < 80}
													class:poor={pct < 60}
												>
													{pct}%
												</span>
											</button>
										{/each}
									</div>
								</div>
							{/if}
						</div>
					</div>
				{/if}
			</div>
		{/if}
	</main>

	<!-- Session History Slide-Over Drawer / Mobile Bottom Sheet -->
	{#if showHistoryDrawer}
		<!-- svelte-ignore a11y_click_events_have_key_events -->
		<!-- svelte-ignore a11y_no_static_element_interactions -->
		<div class="drawer-backdrop" onclick={() => (showHistoryDrawer = false)}>
			<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
			<aside class="history-drawer" onclick={(e) => e.stopPropagation()} aria-label="Session history">
				<div class="drawer-header">
					<div class="modal-title-group">
						<span class="modal-tag">
							{currentUser ? `SIGNED IN AS ${currentUser.username.toUpperCase()}` : 'CROSS-DEVICE LIBRARY'}
						</span>
						<h3 class="modal-main-title">Sessions</h3>
					</div>
					<div class="drawer-header-actions">
						{#if currentUser}
							<button type="button" class="drawer-logout-btn" onclick={logout}>Logout</button>
						{/if}
						<button
							type="button"
							class="modal-close-btn"
							onclick={() => (showHistoryDrawer = false)}
							aria-label="Close session history"
						>
							×
						</button>
					</div>
				</div>
				<div class="drawer-body">
					<SessionHistory
						{sessions}
						activeSessionId={sessionId}
						loading={historyLoading}
						error={historyError}
						onSelect={openSession}
						onDelete={deleteSession}
						onRefresh={fetchSessions}
					/>
				</div>
			</aside>
		</div>
	{/if}

	{#if showAuthModal}
		<AuthModal
			initialMode={authModalMode}
			onAuthenticated={handleAuthenticated}
			onClose={() => (showAuthModal = false)}
		/>
	{/if}
</div>

<style>
	/* --- App Shell & Layout --- */
	.studio-app {
		display: flex;
		flex-direction: column;
		min-height: 100vh;
		min-height: 100dvh;
		background: #090a0f;
		color: #f1f5f9;
		font-family: 'SF Pro Display', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
	}

	.studio-navbar {
		position: sticky;
		top: 0;
		z-index: 40;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		padding: calc(10px + var(--safe-top)) 20px 10px;
		background: rgba(13, 15, 23, 0.94);
		backdrop-filter: blur(12px);
		-webkit-backdrop-filter: blur(12px);
		border-bottom: 1px solid #1e2029;
		min-height: 54px;
	}

	.navbar-left {
		display: flex;
		align-items: center;
		gap: 16px;
		min-width: 0;
	}

	.studio-logo-badge {
		display: flex;
		align-items: center;
		gap: 8px;
		flex-shrink: 0;
	}

	.logo-icon {
		color: #38bdf8;
		font-size: 14px;
	}

	.logo-text {
		font-size: 15px;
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
		flex-shrink: 0;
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
		50% { transform: scale(1.25); opacity: 0.65; }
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
		min-width: 0;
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
		min-width: 0;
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
		flex-shrink: 0;
	}

	.navbar-right {
		display: flex;
		align-items: center;
		gap: 8px;
		flex-shrink: 0;
	}

	.nav-btn-secondary {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		background: #11131a;
		border: 1px solid #1e2029;
		color: #cbd5e1;
		border-radius: 8px;
		padding: 7px 11px;
		font-size: 12px;
		font-weight: 600;
		cursor: pointer;
		transition: all 0.15s ease;
		min-height: 34px;
	}

	.nav-btn-secondary:hover {
		background: #181b26;
		border-color: #2e3448;
		color: #f1f5f9;
	}

	.nav-btn-primary {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		background: #38bdf8;
		border: 1px solid #38bdf8;
		color: #090a0f;
		border-radius: 8px;
		padding: 7px 13px;
		font-size: 12px;
		font-weight: 700;
		cursor: pointer;
		min-height: 34px;
		transition: background 0.15s ease;
	}

	.nav-btn-primary:hover {
		background: #25b4f4;
	}

	.nav-user-btn {
		padding: 4px 10px 4px 5px;
	}

	.user-avatar {
		width: 22px;
		height: 22px;
		border-radius: 50%;
		background: rgba(56, 189, 248, 0.2);
		color: #38bdf8;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		font-size: 11px;
		font-weight: 800;
	}

	.inline-auth-prompt {
		margin-top: 22px;
		padding: 14px 16px;
		border-radius: 10px;
		background: #0d0f17;
		border: 1px dashed #242b3d;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		flex-wrap: wrap;
	}

	.inline-auth-prompt p {
		margin: 0;
		font-size: 12px;
		color: #94a3b8;
		line-height: 1.45;
		flex: 1;
		min-width: 180px;
	}

	.inline-auth-btn {
		padding: 8px 13px;
		border-radius: 8px;
		border: 1px solid #38bdf8;
		background: rgba(56, 189, 248, 0.12);
		color: #38bdf8;
		font-size: 12px;
		font-weight: 700;
		cursor: pointer;
		white-space: nowrap;
	}

	.inline-auth-btn:hover {
		background: #38bdf8;
		color: #090a0f;
	}

	.drawer-header-actions {
		display: flex;
		align-items: center;
		gap: 8px;
	}

	.drawer-logout-btn {
		background: #141722;
		border: 1px solid #262e42;
		color: #cbd5e1;
		font-size: 11.5px;
		font-weight: 600;
		padding: 6px 10px;
		border-radius: 7px;
		cursor: pointer;
	}

	.drawer-logout-btn:hover {
		border-color: #ef4444;
		color: #fca5a5;
	}

	.nav-badge {
		background: rgba(56, 189, 248, 0.16);
		color: #38bdf8;
		font-size: 10px;
		font-family: monospace;
		font-weight: 700;
		padding: 1px 5px;
		border-radius: 10px;
		line-height: 1.3;
	}

	.mobile-session-bar {
		display: none;
	}

	.studio-error-banner {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 10px 20px;
		background: rgba(239, 68, 68, 0.12);
		border-bottom: 1px solid rgba(239, 68, 68, 0.3);
		color: #fca5a5;
		font-size: 13px;
		line-height: 1.4;
	}

	.dismiss-btn {
		background: none;
		border: none;
		color: #f87171;
		font-size: 20px;
		line-height: 1;
		margin-left: auto;
		cursor: pointer;
		padding: 4px 8px;
		flex-shrink: 0;
	}

	.studio-main {
		flex: 1;
		display: flex;
		flex-direction: column;
		padding: 16px 20px 20px;
		width: 100%;
	}

	/* --- Upload Stage --- */
	.upload-stage-container {
		display: flex;
		align-items: center;
		justify-content: center;
		flex: 1;
		padding: 24px 0;
	}

	.upload-card {
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 16px;
		padding: 36px;
		max-width: 640px;
		width: 100%;
		box-shadow: 0 10px 30px rgba(0, 0, 0, 0.4);
	}

	.restoring-card {
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 14px;
		max-width: 340px;
		padding: 40px 24px;
	}

	.spinner-large {
		width: 28px;
		height: 28px;
		border: 3px solid #1e2436;
		border-top-color: #38bdf8;
		border-radius: 50%;
		animation: spin 0.7s linear infinite;
	}

	.restoring-text {
		margin: 0;
		font-size: 13px;
		color: #94a3b8;
		font-weight: 600;
	}

	.upload-card-header {
		text-align: center;
		margin-bottom: 24px;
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
		font-size: 23px;
		font-weight: 700;
		color: #f8fafc;
		margin: 0 0 8px;
	}

	.upload-main-desc {
		font-size: 13px;
		color: #94a3b8;
		line-height: 1.55;
		margin: 0;
	}

	.file-preview-card {
		display: flex;
		align-items: center;
		gap: 14px;
		background: #141722;
		border: 1px solid #1e2436;
		border-radius: 10px;
		padding: 14px 16px;
		margin-bottom: 18px;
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
		padding: 6px 8px;
		flex-shrink: 0;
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
		border-radius: 10px;
		padding: 14px 20px;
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
		opacity: 0.65;
		cursor: not-allowed;
	}

	.inline-history-section {
		margin-top: 26px;
		padding-top: 22px;
		border-top: 1px solid #1e2029;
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
		gap: 14px;
		flex: 1;
	}

	/* --- TIER 1: TOP STAGE --- */
	.mobile-stage-tabs {
		display: none;
	}

	.top-stage-grid {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 14px;
		min-height: 380px;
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
		min-width: 0;
		box-shadow: 0 4px 20px rgba(0, 0, 0, 0.25);
	}

	.panel-header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 10px 14px;
		background: #141722;
		border-bottom: 1px solid #1e2029;
		min-height: 40px;
		gap: 8px;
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
		min-width: 0;
	}

	.tag-accent-bar {
		width: 3px;
		height: 14px;
		border-radius: 1.5px;
		flex-shrink: 0;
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

	.stage-header-actions {
		display: flex;
		align-items: center;
		gap: 8px;
		flex-shrink: 0;
	}

	.btn-caption-toggle {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		font-family: monospace;
		font-size: 10.5px;
		font-weight: 800;
		letter-spacing: 0.5px;
		padding: 3px 7px;
		border-radius: 5px;
		border: 1px solid #262e42;
		background: #0d0f17;
		color: #64748b;
		cursor: pointer;
		transition: all 0.15s ease;
	}

	.btn-caption-toggle:hover {
		border-color: #3a4663;
		color: #cbd5e1;
	}

	.btn-caption-toggle.active {
		border-color: rgba(56, 189, 248, 0.55);
		background: rgba(56, 189, 248, 0.16);
		color: #38bdf8;
	}

	.btn-caption-toggle:not(.active) span {
		text-decoration: line-through;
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
		flex-shrink: 0;
	}

	/* Left: Video / Audio Booth Viewport */
	.stage-display-viewport {
		position: relative;
		flex: 1;
		background: #08090e;
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		overflow: hidden;
		min-height: 220px;
	}

	.stage-display-viewport.is-video {
		background: #000;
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
		gap: 16px;
		height: 100%;
		width: 100%;
		padding: 20px 16px;
		background: radial-gradient(circle at center, #141824 0%, #08090e 80%);
	}

	.soundwave-core {
		position: relative;
		width: 76px;
		height: 76px;
		display: flex;
		align-items: center;
		justify-content: center;
	}

	.mic-glyph {
		width: 58px;
		height: 58px;
		border-radius: 50%;
		background: #11131a;
		border: 1px solid #1e2029;
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 2;
		transition: border-color 0.2s ease, box-shadow 0.2s ease;
	}

	.mic-glyph.recording {
		border-color: rgba(239, 68, 68, 0.7);
		box-shadow: 0 0 18px rgba(239, 68, 68, 0.35);
	}

	.pulse-ring {
		position: absolute;
		border-radius: 50%;
		border: 1px solid rgba(56, 189, 248, 0.4);
		pointer-events: none;
	}

	.soundwave-core.active .r1 {
		width: 72px;
		height: 72px;
		animation: pulse-wave 1.8s ease-out infinite;
	}

	.soundwave-core.active .r2 {
		width: 92px;
		height: 92px;
		animation: pulse-wave 1.8s ease-out 0.6s infinite;
	}

	.soundwave-core.active .r3 {
		width: 112px;
		height: 112px;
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
		max-width: 85%;
		text-align: center;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	/* Floating Real-Time Karaoke Subtitle Overlay */
	.karaoke-subtitle-overlay {
		position: absolute;
		bottom: 14px;
		left: 50%;
		transform: translateX(-50%);
		width: 92%;
		max-width: 580px;
		background: rgba(9, 10, 15, 0.88);
		backdrop-filter: blur(14px);
		-webkit-backdrop-filter: blur(14px);
		border: 1px solid rgba(255, 255, 255, 0.12);
		border-radius: 18px;
		padding: 10px 18px;
		text-align: center;
		box-shadow: 0 8px 24px rgba(0, 0, 0, 0.6);
		z-index: 10;
		pointer-events: none;
	}

	.karaoke-words-container {
		display: flex;
		flex-wrap: wrap;
		gap: 4px 8px;
		justify-content: center;
		align-items: center;
	}

	.karaoke-word {
		font-size: 16px;
		font-weight: 600;
		color: #64748b;
		transition: color 0.1s ease, transform 0.1s ease, text-shadow 0.1s ease;
		display: inline-block;
	}

	.karaoke-word.spoken {
		color: #94a3b8;
	}

	.karaoke-word.active {
		color: #38bdf8;
		font-weight: 800;
		transform: scale(1.1);
		text-shadow: 0 0 14px rgba(56, 189, 248, 0.85);
	}

	.karaoke-fallback-text {
		margin: 0;
		font-size: 15px;
		font-weight: 600;
		color: #f1f5f9;
		line-height: 1.4;
	}

	/* Right: Dialogue Segments Panel */
	.btn-select-all {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		background: #0d0f17;
		border: 1px solid #1e2436;
		color: #94a3b8;
		padding: 5px 10px;
		border-radius: 6px;
		font-size: 11px;
		font-weight: 600;
		cursor: pointer;
		transition: all 0.15s ease;
		flex-shrink: 0;
	}

	.btn-select-all:hover {
		background: #181d2c;
		border-color: #38bdf8;
		color: #f1f5f9;
	}

	.cue-cards-scroller {
		flex: 1;
		overflow-y: auto;
		-webkit-overflow-scrolling: touch;
		padding: 10px;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}

	.cue-card {
		background: #141722;
		border: 1px solid #1e2436;
		border-radius: 9px;
		padding: 10px 12px;
		cursor: pointer;
		transition: all 0.15s ease;
		display: flex;
		flex-direction: column;
		gap: 6px;
		user-select: none;
	}

	.cue-card:hover {
		background: #181d2c;
		border-color: #2e3852;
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
		gap: 8px;
	}

	.cue-checkbox-cell {
		display: flex;
		align-items: center;
		justify-content: center;
		width: 28px;
		height: 28px;
		margin: -4px 0 -4px -4px;
		cursor: pointer;
		flex-shrink: 0;
	}

	.cue-custom-checkbox {
		width: 17px;
		height: 17px;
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
		padding-left: 2px;
	}

	/* --- TIER 2: MIDDLE SHELF --- */
	.middle-shelf-section {
		display: flex;
		flex-direction: column;
		gap: 8px;
		min-width: 0;
	}

	.view-mode-switch {
		display: flex;
		gap: 3px;
		align-self: flex-end;
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 8px;
		padding: 3px;
	}

	.view-mode-switch button {
		background: none;
		border: none;
		color: #64748b;
		font-size: 10.5px;
		font-weight: 700;
		letter-spacing: 0.5px;
		padding: 5px 10px;
		border-radius: 6px;
		cursor: pointer;
		font-family: monospace;
		text-transform: uppercase;
	}

	.view-mode-switch button.active {
		background: rgba(56, 189, 248, 0.16);
		color: #38bdf8;
	}

	/* --- TIER 3: BOTTOM STUDIO DOCK --- */
	.bottom-studio-dock {
		position: relative;
		display: flex;
		align-items: center;
		gap: 16px;
		padding: 12px 18px;
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 12px;
		box-shadow: 0 4px 20px rgba(0, 0, 0, 0.3);
	}

	.mobile-rec-strip {
		display: none;
	}

	.dock-secondary-controls {
		flex: 1;
		display: flex;
		align-items: center;
		gap: 16px;
		min-width: 0;
	}

	.dock-block {
		display: flex;
		align-items: center;
		gap: 12px;
	}

	.mobile-dock-right {
		display: none;
	}

	/* 1. Transport */
	.transport-buttons {
		display: flex;
		align-items: center;
		gap: 10px;
	}

	.btn-studio-record {
		width: 46px;
		height: 46px;
		border-radius: 50%;
		background: #181b24;
		border: 2px solid #ef4444;
		display: flex;
		align-items: center;
		justify-content: center;
		cursor: pointer;
		transition: all 0.2s ease;
		position: relative;
		flex-shrink: 0;
	}

	.btn-studio-record:hover {
		background: #222634;
		box-shadow: 0 0 14px rgba(239, 68, 68, 0.4);
	}

	.rec-circle {
		width: 17px;
		height: 17px;
		border-radius: 50%;
		background: #ef4444;
	}

	.btn-studio-record.recording {
		background: #ef4444;
		box-shadow: 0 0 18px rgba(239, 68, 68, 0.8);
		animation: pulse-red 1s infinite;
	}

	.rec-square {
		width: 15px;
		height: 15px;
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
		flex-shrink: 0;
	}

	.btn-studio-play:hover:not(:disabled) {
		background: #25b4f4;
		transform: scale(1.05);
	}

	.btn-studio-play:disabled {
		opacity: 0.45;
		cursor: not-allowed;
	}

	.transport-readout {
		display: flex;
		align-items: baseline;
		gap: 4px;
		background: #0d0f17;
		padding: 6px 10px;
		border-radius: 6px;
		border: 1px solid #1e2436;
		font-family: monospace;
		flex-shrink: 0;
	}

	.timecode-main {
		font-size: 14px;
		font-weight: 700;
		color: #f1f5f9;
	}

	.timecode-total {
		font-size: 11px;
		color: #64748b;
	}

	.btn-studio-compare {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		background: #1e2436;
		border: 1px solid #38bdf8;
		color: #38bdf8;
		padding: 8px 13px;
		border-radius: 8px;
		font-size: 12.5px;
		font-weight: 700;
		cursor: pointer;
		transition: all 0.15s ease;
		box-shadow: 0 0 10px rgba(56, 189, 248, 0.15);
		white-space: nowrap;
		flex-shrink: 0;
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
		flex: 1;
		display: flex;
		gap: 12px;
		padding: 0 12px;
		border-left: 1px solid #1e2029;
		border-right: 1px solid #1e2029;
		min-width: 0;
	}

	.channel-strip {
		display: flex;
		align-items: center;
		gap: 8px;
		background: #141722;
		border: 1px solid #1e2436;
		padding: 6px 10px;
		border-radius: 8px;
		flex: 1;
		min-width: 150px;
	}

	.channel-strip.disabled {
		opacity: 0.4;
	}

	.channel-header {
		display: flex;
		align-items: center;
		gap: 6px;
		min-width: 58px;
	}

	.track-dot {
		width: 8px;
		height: 8px;
		border-radius: 50%;
		flex-shrink: 0;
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
		padding: 4px 6px;
		border-radius: 4px;
		cursor: pointer;
		flex-shrink: 0;
	}

	.btn-track-mute.muted {
		background: #ef4444;
		border-color: #ef4444;
		color: #fff;
	}

	.slider-with-label {
		display: flex;
		align-items: center;
		gap: 6px;
		flex: 1;
		min-width: 0;
	}

	.slider-with-label input[type="range"] {
		flex: 1;
		min-width: 50px;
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
		min-width: 150px;
		max-width: 200px;
	}

	.mic-selector-compact {
		display: flex;
		align-items: center;
		gap: 6px;
		background: #141722;
		border: 1px solid #1e2436;
		padding: 5px 8px;
		border-radius: 6px;
	}

	.studio-mic-select {
		background: none;
		border: none;
		color: #cbd5e1;
		font-size: 11px;
		font-weight: 500;
		width: 100%;
		min-width: 0;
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
	.score-dock {
		flex-shrink: 0;
	}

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
		padding: 8px 12px;
		border-radius: 8px;
		background: #141722;
		border: 1px solid #1e2436;
		color: #64748b;
		font-size: 10px;
		font-weight: 700;
		letter-spacing: 1px;
		font-family: monospace;
		white-space: nowrap;
	}

	/* --- Score Modal & Attempt History --- */
	.score-modal-backdrop,
	.drawer-backdrop {
		position: fixed;
		inset: 0;
		background: rgba(0, 0, 0, 0.72);
		backdrop-filter: blur(8px);
		-webkit-backdrop-filter: blur(8px);
		display: flex;
		align-items: center;
		justify-content: center;
		z-index: 100;
		padding: 20px;
	}

	.drawer-backdrop {
		justify-content: flex-end;
		padding: 0;
	}

	.history-drawer {
		width: min(420px, 100vw);
		height: 100%;
		height: 100dvh;
		background: #0f1118;
		border-left: 1px solid #1e2029;
		display: flex;
		flex-direction: column;
		box-shadow: -12px 0 36px rgba(0, 0, 0, 0.55);
	}

	.drawer-header {
		display: flex;
		align-items: flex-start;
		justify-content: space-between;
		padding: calc(18px + var(--safe-top)) 20px 16px;
		border-bottom: 1px solid #1e2029;
	}

	.drawer-body {
		flex: 1;
		overflow-y: auto;
		-webkit-overflow-scrolling: touch;
		padding: 16px 20px calc(24px + var(--safe-bottom));
	}

	.score-modal-card {
		background: #11131a;
		border: 1px solid #1e2029;
		border-radius: 16px;
		padding: 22px;
		max-width: 480px;
		width: 100%;
		max-height: 88dvh;
		overflow-y: auto;
		box-shadow: 0 16px 40px rgba(0, 0, 0, 0.6);
		display: flex;
		flex-direction: column;
		gap: 16px;
	}

	.modal-card-header {
		display: flex;
		align-items: flex-start;
		justify-content: space-between;
		gap: 12px;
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
		font-size: 26px;
		line-height: 1;
		cursor: pointer;
		padding: 2px 6px;
		min-width: 36px;
		min-height: 36px;
	}

	.modal-close-btn:hover {
		color: #fff;
	}

	.attempt-history-box {
		display: flex;
		flex-direction: column;
		gap: 8px;
		padding-top: 12px;
		border-top: 1px solid #1e2029;
	}

	.attempt-history-title {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: 10.5px;
		font-weight: 700;
		letter-spacing: 1px;
		color: #94a3b8;
	}

	.attempt-history-list {
		display: flex;
		flex-direction: column;
		gap: 6px;
		max-height: 180px;
		overflow-y: auto;
	}

	.attempt-history-row {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 9px 12px;
		border-radius: 8px;
		background: #141722;
		border: 1px solid #1e2436;
		color: #cbd5e1;
		cursor: pointer;
		font-size: 12px;
		transition: all 0.15s ease;
	}

	.attempt-history-row:hover {
		background: #181d2c;
		border-color: #2e3852;
	}

	.attempt-history-row.active {
		border-color: #38bdf8;
		background: #111c2b;
	}

	.att-index {
		font-family: monospace;
		font-weight: 700;
		color: #38bdf8;
	}

	.att-time {
		flex: 1;
		text-align: left;
		color: #94a3b8;
		font-size: 11.5px;
	}

	.att-score {
		font-family: monospace;
		font-weight: 800;
		font-size: 12.5px;
	}

	.att-score.excellent { color: #22c55e; }
	.att-score.good { color: #fb923c; }
	.att-score.poor { color: #ef4444; }

	/* --- Responsive: Tablet / Small Desktop --- */
	@media (max-width: 1100px) {
		.top-stage-grid {
			grid-template-columns: 1fr;
			height: auto;
			max-height: none;
			min-height: 0;
		}

		.stage-display-viewport.is-video {
			aspect-ratio: 16 / 9;
			max-height: 44dvh;
		}

		.cue-cards-scroller {
			max-height: 300px;
		}

		.bottom-studio-dock {
			flex-wrap: wrap;
		}

		.dock-secondary-controls {
			width: 100%;
			flex-wrap: wrap;
		}

		.mixer-dock {
			border-left: none;
			border-right: none;
			padding: 0;
		}
	}

	/* --- Responsive: Mobile --- */
	@media (max-width: 768px) {
		.studio-navbar {
			padding: calc(8px + var(--safe-top)) 12px 8px;
			min-height: 50px;
		}

		.logo-sub,
		.status-label,
		.navbar-center {
			display: none;
		}

		.studio-status-indicator {
			padding: 5px;
			border-radius: 50%;
		}

		.navbar-left {
			gap: 10px;
		}

		.nav-btn-secondary {
			padding: 6px 10px;
		}

		.mobile-session-bar {
			display: flex;
			align-items: center;
			justify-content: space-between;
			gap: 10px;
			padding: 7px 12px;
			background: #0d0f17;
			border-bottom: 1px solid #1e2029;
			font-size: 12px;
		}

		.mobile-session-info {
			display: flex;
			align-items: center;
			gap: 8px;
			min-width: 0;
		}

		.mobile-session-name {
			color: #e2e8f0;
			font-weight: 600;
			overflow: hidden;
			text-overflow: ellipsis;
			white-space: nowrap;
		}

		.mobile-session-dur {
			color: #64748b;
			font-family: monospace;
			font-size: 11px;
			flex-shrink: 0;
		}

		.mobile-takes-btn {
			background: #141722;
			border: 1px solid #262e42;
			color: #38bdf8;
			font-size: 11px;
			font-weight: 700;
			font-family: monospace;
			padding: 3px 8px;
			border-radius: 6px;
			flex-shrink: 0;
			cursor: pointer;
		}

		.studio-main {
			padding: 10px 10px 16px;
		}

		.studio-main.in-studio {
			padding-bottom: calc(92px + var(--safe-bottom));
		}

		.upload-stage-container {
			padding: 12px 0;
			align-items: flex-start;
		}

		.upload-card {
			padding: 22px 16px;
			border-radius: 14px;
		}

		.upload-main-title {
			font-size: 20px;
		}

		.daw-workspace {
			gap: 10px;
		}

		.mobile-stage-tabs {
			display: grid;
			grid-template-columns: 1fr 1fr;
			gap: 6px;
			padding: 4px;
			background: #11131a;
			border: 1px solid #1e2029;
			border-radius: 10px;
		}

		.mobile-tab-btn {
			display: inline-flex;
			align-items: center;
			justify-content: center;
			gap: 7px;
			padding: 9px 10px;
			border-radius: 7px;
			border: 1px solid transparent;
			background: transparent;
			color: #94a3b8;
			font-size: 12.5px;
			font-weight: 700;
			cursor: pointer;
			transition: all 0.15s ease;
		}

		.mobile-tab-btn.active {
			background: #1a2030;
			border-color: #2e3a54;
			color: #f8fafc;
			box-shadow: 0 2px 8px rgba(0, 0, 0, 0.3);
		}

		.tab-dot {
			width: 7px;
			height: 7px;
			border-radius: 50%;
			flex-shrink: 0;
		}

		.tab-dot.blue {
			background: #38bdf8;
		}

		.tab-dot.orange {
			background: #fb923c;
		}

		.tab-count {
			background: #0d0f17;
			border: 1px solid #262e42;
			color: #cbd5e1;
			font-size: 10px;
			font-family: monospace;
			padding: 1px 6px;
			border-radius: 10px;
		}

		.stage-panel.mobile-hidden {
			display: none;
		}

		.top-stage-grid {
			gap: 10px;
		}

		.stage-display-viewport {
			min-height: 170px;
		}

		.stage-display-viewport.is-video {
			aspect-ratio: 16 / 9;
			max-height: 36dvh;
		}

		.audio-booth-stage {
			gap: 10px;
			padding: 16px 12px 8px;
			justify-content: center;
		}

		.audio-booth-title {
			font-size: 12px;
		}

		/* Keep karaoke subtitles cleanly below mic graphic on audio-only mobile */
		.karaoke-subtitle-overlay.audio-flow {
			position: static;
			transform: none;
			width: calc(100% - 20px);
			margin: 4px 10px 12px;
			border-radius: 12px;
			padding: 8px 12px;
		}

		.karaoke-subtitle-overlay {
			bottom: 8px;
			width: 94%;
			padding: 6px 12px;
			border-radius: 12px;
		}

		.karaoke-word {
			font-size: 14px;
		}

		.karaoke-fallback-text {
			font-size: 13.5px;
		}

		.cue-cards-scroller {
			max-height: 230px;
			padding: 8px;
			gap: 6px;
		}

		.cue-card {
			padding: 9px 10px;
		}

		.cue-checkbox-cell {
			width: 34px;
			height: 34px;
			margin: -6px 0 -6px -6px;
		}

		.cue-custom-checkbox {
			width: 19px;
			height: 19px;
		}

		.cue-sentence-text {
			font-size: 13px;
		}

		/* Sticky Mobile Bottom Recording Dock */
		.bottom-studio-dock {
			position: fixed;
			left: 0;
			right: 0;
			bottom: 0;
			z-index: 50;
			flex-direction: column-reverse;
			align-items: stretch;
			gap: 0;
			padding: 10px 12px calc(10px + var(--safe-bottom));
			border-radius: 16px 16px 0 0;
			border-left: none;
			border-right: none;
			border-bottom: none;
			background: rgba(15, 17, 25, 0.96);
			backdrop-filter: blur(18px);
			-webkit-backdrop-filter: blur(18px);
			box-shadow: 0 -8px 28px rgba(0, 0, 0, 0.55);
		}

		.bottom-studio-dock.is-recording {
			border-top-color: rgba(239, 68, 68, 0.7);
		}

		.mobile-rec-strip {
			display: block;
			position: absolute;
			top: 0;
			left: 0;
			right: 0;
			height: 3px;
			background: rgba(239, 68, 68, 0.18);
			overflow: hidden;
			border-radius: 16px 16px 0 0;
		}

		.mobile-rec-level {
			height: 100%;
			background: linear-gradient(90deg, #22c55e, #eab308, #ef4444);
			transition: width 0.06s linear;
		}

		.transport-dock {
			width: 100%;
			justify-content: space-between;
			gap: 8px;
		}

		.btn-studio-record {
			width: 52px;
			height: 52px;
		}

		.btn-studio-play {
			width: 46px;
			height: 46px;
		}

		.transport-readout {
			padding: 6px 8px;
			gap: 3px;
		}

		.timecode-main {
			font-size: 13px;
		}

		.timecode-total {
			display: none;
		}

		.btn-studio-compare {
			padding: 9px 11px;
			font-size: 12px;
		}

		.mobile-dock-right {
			display: flex;
			align-items: center;
			gap: 6px;
			margin-left: auto;
		}

		.mobile-score-chip {
			font-family: monospace;
			font-size: 12px;
			font-weight: 800;
			padding: 6px 8px;
			border-radius: 8px;
			border: 1px solid;
			background: #141722;
			cursor: pointer;
		}

		.mobile-score-chip.excellent {
			color: #22c55e;
			border-color: rgba(34, 197, 94, 0.45);
		}
		.mobile-score-chip.good {
			color: #fb923c;
			border-color: rgba(251, 146, 60, 0.45);
		}
		.mobile-score-chip.poor {
			color: #ef4444;
			border-color: rgba(239, 68, 68, 0.45);
		}

		.btn-mobile-mixer-toggle {
			width: 40px;
			height: 40px;
			display: flex;
			align-items: center;
			justify-content: center;
			border-radius: 10px;
			background: #141722;
			border: 1px solid #242b3d;
			color: #94a3b8;
			cursor: pointer;
			flex-shrink: 0;
		}

		.btn-mobile-mixer-toggle.active {
			border-color: #38bdf8;
			color: #38bdf8;
			background: #122031;
		}

		.dock-secondary-controls {
			display: none;
			flex-direction: column;
			align-items: stretch;
			gap: 10px;
			padding-bottom: 12px;
			margin-bottom: 10px;
			border-bottom: 1px solid #1e2029;
		}

		.bottom-studio-dock.mobile-expanded .dock-secondary-controls {
			display: flex;
		}

		.mixer-dock {
			flex-direction: column;
			gap: 8px;
		}

		.channel-strip {
			min-width: 0;
			width: 100%;
		}

		.mic-vu-dock {
			min-width: 0;
			max-width: none;
			width: 100%;
		}

		.score-dock {
			width: 100%;
		}

		.score-status-pill,
		.score-placeholder-pill {
			width: 100%;
			justify-content: center;
		}

		/* Bottom sheet modals on mobile */
		.score-modal-backdrop {
			align-items: flex-end;
			padding: 0;
		}

		.score-modal-card {
			border-radius: 18px 18px 0 0;
			max-width: none;
			padding: 18px 16px calc(22px + var(--safe-bottom));
			max-height: 85dvh;
		}

		.drawer-backdrop {
			align-items: flex-end;
		}

		.history-drawer {
			width: 100vw;
			height: 82dvh;
			border-left: none;
			border-top: 1px solid #1e2029;
			border-radius: 18px 18px 0 0;
		}

		.drawer-header {
			padding: 16px 16px 12px;
		}

		.drawer-body {
			padding: 14px 16px calc(20px + var(--safe-bottom));
		}
	}

	@media (max-width: 400px) {
		.nav-btn-label {
			display: none;
		}

		.transport-readout {
			display: none;
		}
	}
</style>
