export interface Word {
	word: string;
	start: number;
	end: number;
}

export interface PauseRegion {
	start: number;
	end: number;
}

export interface SentenceSegment {
	id: number;
	index: number;
	text: string;
	start: number;
	end: number;
}

export interface ReferenceData {
	words: Word[];
	sentences?: SentenceSegment[];
	times: number[];
	rms: number[];
	pitch: number[];
	pause_mask: boolean[];
	pause_regions: PauseRegion[];
	cps: number[];
	duration: number;
	sample_rate: number;
	session_id?: string;
	filename?: string;
	is_video?: boolean;
	media_url?: string;
	created_at?: string;
}

export interface ScoreData {
	overall: number;
	timing: number;
	pitch: number;
	rhythm: number;
	pacing: number;
}

export interface AttemptRecord {
	id: string;
	created_at: string;
	sentence_ids: number[];
	master_start: number;
	master_end: number | null;
	score: ScoreData;
	attempt_reference?: ReferenceData | null;
	audio_url: string | null;
}

export interface ComparisonResponse extends ScoreData {
	attempt?: ReferenceData;
	attempt_id?: string;
	attempt_url?: string | null;
	attempt_record?: AttemptRecord;
}

export interface SessionSummary {
	id: string;
	filename: string;
	is_video: boolean;
	duration: number;
	sentence_count: number;
	word_count: number;
	attempt_count: number;
	best_score: number | null;
	latest_score: number | null;
	created_at: string;
	updated_at: string;
	media_url: string;
}

export interface SessionDetail extends SessionSummary {
	reference: ReferenceData;
	attempts: AttemptRecord[];
}

export interface AuthUser {
	id: string;
	username: string;
	created_at: string;
}

export interface AuthResponse {
	token: string;
	user: AuthUser;
}
