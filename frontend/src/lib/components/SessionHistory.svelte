<script lang="ts">
	import type { SessionSummary } from '$lib/types';

	interface Props {
		sessions: SessionSummary[];
		activeSessionId?: string | null;
		loading?: boolean;
		error?: string | null;
		onSelect: (sessionId: string) => void;
		onDelete: (sessionId: string) => void;
		onRefresh: () => void;
		compact?: boolean;
	}

	let {
		sessions,
		activeSessionId = null,
		loading = false,
		error = null,
		onSelect,
		onDelete,
		onRefresh,
		compact = false
	}: Props = $props();

	let confirmingDeleteId = $state<string | null>(null);

	function formatRelativeTime(iso: string): string {
		const date = new Date(iso);
		if (Number.isNaN(date.getTime())) return '';
		const diffSec = Math.floor((Date.now() - date.getTime()) / 1000);
		if (diffSec < 60) return 'Just now';
		const diffMin = Math.floor(diffSec / 60);
		if (diffMin < 60) return `${diffMin}m ago`;
		const diffHr = Math.floor(diffMin / 60);
		if (diffHr < 24) return `${diffHr}h ago`;
		const diffDay = Math.floor(diffHr / 24);
		if (diffDay === 1) return 'Yesterday';
		if (diffDay < 7) return `${diffDay}d ago`;
		return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
	}

	function scoreTone(score: number | null): 'excellent' | 'good' | 'poor' | 'none' {
		if (score === null || score === undefined) return 'none';
		if (score >= 80) return 'excellent';
		if (score >= 60) return 'good';
		return 'poor';
	}
</script>

<div class="history-root" class:compact>
	<div class="history-toolbar">
		<div class="history-heading">
			<span class="history-accent"></span>
			<span>{compact ? 'RECENT SESSIONS' : 'SESSION HISTORY'}</span>
			<span class="history-count">{sessions.length}</span>
		</div>
		<button
			type="button"
			class="history-refresh-btn"
			onclick={onRefresh}
			disabled={loading}
			aria-label="Refresh session history"
			title="Refresh sessions"
		>
			<svg
				class:spinning={loading}
				width="14"
				height="14"
				viewBox="0 0 24 24"
				fill="none"
				stroke="currentColor"
				stroke-width="2"
			>
				<path d="M21 12a9 9 0 1 1-2.64-6.36" />
				<polyline points="21 3 21 9 15 9" />
			</svg>
			<span>Refresh</span>
		</button>
	</div>

	{#if error}
		<div class="history-error">{error}</div>
	{/if}

	{#if loading && sessions.length === 0}
		<div class="history-empty">
			<span class="history-spinner"></span>
			<span>Loading sessions...</span>
		</div>
	{:else if sessions.length === 0}
		<div class="history-empty">
			<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#475569" stroke-width="1.75">
				<circle cx="12" cy="12" r="9" />
				<polyline points="12 7 12 12 15 15" />
			</svg>
			<p class="empty-title">No saved sessions yet</p>
			<p class="empty-sub">Analyze an audio or video track and it will appear here across all your devices.</p>
		</div>
	{:else}
		<div class="history-list" role="list">
			{#each sessions as session (session.id)}
				{@const isActive = session.id === activeSessionId}
				{@const tone = scoreTone(session.best_score)}
				{@const isConfirming = confirmingDeleteId === session.id}
				<div class="history-item" class:active={isActive} role="listitem">
					<button
						type="button"
						class="history-item-main"
						onclick={() => {
							confirmingDeleteId = null;
							onSelect(session.id);
						}}
					>
						<div class="item-icon" class:video={session.is_video}>
							{#if session.is_video}
								<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
									<rect x="2" y="4" width="20" height="16" rx="2" />
									<polygon points="10 9 15 12 10 15 10 9" />
								</svg>
							{:else}
								<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
									<path d="M9 18V5l12-2v13" />
									<circle cx="6" cy="18" r="3" />
									<circle cx="18" cy="16" r="3" />
								</svg>
							{/if}
						</div>

						<div class="item-body">
							<div class="item-title-row">
								<span class="item-title">{session.filename}</span>
								{#if isActive}
									<span class="active-badge">OPEN</span>
								{/if}
							</div>
							<div class="item-meta">
								<span>{session.duration.toFixed(1)}s</span>
								<span class="sep">•</span>
								<span>{session.sentence_count} cues</span>
								<span class="sep">•</span>
								<span>{session.attempt_count} {session.attempt_count === 1 ? 'take' : 'takes'}</span>
								<span class="sep">•</span>
								<span>{formatRelativeTime(session.updated_at)}</span>
							</div>
						</div>

						{#if session.best_score !== null}
							<span class="item-score {tone}">{Math.round(session.best_score)}%</span>
						{/if}
					</button>

					<div class="item-actions">
						{#if isConfirming}
							<button
								type="button"
								class="confirm-delete-btn"
								onclick={() => {
									confirmingDeleteId = null;
									onDelete(session.id);
								}}
							>
								Delete
							</button>
							<button
								type="button"
								class="cancel-delete-btn"
								onclick={() => (confirmingDeleteId = null)}
							>
								Cancel
							</button>
						{:else}
							<button
								type="button"
								class="delete-icon-btn"
								onclick={() => (confirmingDeleteId = session.id)}
								aria-label={`Delete ${session.filename}`}
								title="Delete session"
							>
								<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
									<polyline points="3 6 5 6 21 6" />
									<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
									<path d="M10 11v6M14 11v6" />
								</svg>
							</button>
						{/if}
					</div>
				</div>
			{/each}
		</div>
	{/if}
</div>

<style>
	.history-root {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}

	.history-toolbar {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 10px;
	}

	.history-heading {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: 11px;
		font-weight: 700;
		letter-spacing: 1.2px;
		color: #94a3b8;
	}

	.history-accent {
		width: 3px;
		height: 14px;
		border-radius: 1.5px;
		background: #38bdf8;
	}

	.history-count {
		background: #1e2436;
		color: #cbd5e1;
		font-size: 10px;
		font-family: monospace;
		padding: 1px 6px;
		border-radius: 10px;
	}

	.history-refresh-btn {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		background: #141722;
		border: 1px solid #1e2436;
		color: #94a3b8;
		border-radius: 6px;
		padding: 5px 10px;
		font-size: 11px;
		font-weight: 600;
		cursor: pointer;
		transition: all 0.15s ease;
	}

	.history-refresh-btn:hover:not(:disabled) {
		background: #1b2030;
		border-color: #2e3852;
		color: #f1f5f9;
	}

	.history-refresh-btn:disabled {
		opacity: 0.6;
		cursor: not-allowed;
	}

	.spinning {
		animation: spin 0.7s linear infinite;
	}

	.history-error {
		padding: 8px 12px;
		border-radius: 8px;
		background: rgba(239, 68, 68, 0.12);
		border: 1px solid rgba(239, 68, 68, 0.3);
		color: #fca5a5;
		font-size: 12px;
	}

	.history-empty {
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: 8px;
		text-align: center;
		padding: 28px 16px;
		border: 1px dashed #1e2436;
		border-radius: 10px;
		background: #0d0f17;
		color: #64748b;
		font-size: 12px;
	}

	.empty-title {
		margin: 0;
		font-size: 13px;
		font-weight: 600;
		color: #cbd5e1;
	}

	.empty-sub {
		margin: 0;
		max-width: 280px;
		line-height: 1.45;
		color: #64748b;
	}

	.history-spinner {
		width: 18px;
		height: 18px;
		border: 2px solid #242b3d;
		border-top-color: #38bdf8;
		border-radius: 50%;
		animation: spin 0.7s linear infinite;
	}

	@keyframes spin {
		to { transform: rotate(360deg); }
	}

	.history-list {
		display: flex;
		flex-direction: column;
		gap: 8px;
	}

	.history-root.compact .history-list {
		max-height: 260px;
		overflow-y: auto;
		padding-right: 2px;
	}

	.history-item {
		display: flex;
		align-items: stretch;
		gap: 6px;
		background: #141722;
		border: 1px solid #1e2436;
		border-radius: 10px;
		padding: 4px 6px 4px 4px;
		transition: all 0.15s ease;
	}

	.history-item:hover {
		border-color: #2e3852;
		background: #181d2c;
	}

	.history-item.active {
		border-color: #38bdf8;
		background: #111c2b;
		box-shadow: inset 0 0 0 1px rgba(56, 189, 248, 0.25);
	}

	.history-item-main {
		flex: 1;
		min-width: 0;
		display: flex;
		align-items: center;
		gap: 10px;
		background: none;
		border: none;
		color: inherit;
		text-align: left;
		padding: 8px;
		cursor: pointer;
		border-radius: 7px;
	}

	.item-icon {
		width: 34px;
		height: 34px;
		border-radius: 8px;
		background: rgba(56, 189, 248, 0.1);
		color: #38bdf8;
		display: flex;
		align-items: center;
		justify-content: center;
		flex-shrink: 0;
	}

	.item-icon.video {
		background: rgba(251, 146, 60, 0.12);
		color: #fb923c;
	}

	.item-body {
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
		gap: 3px;
	}

	.item-title-row {
		display: flex;
		align-items: center;
		gap: 6px;
		min-width: 0;
	}

	.item-title {
		font-size: 13px;
		font-weight: 600;
		color: #f1f5f9;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}

	.active-badge {
		flex-shrink: 0;
		font-size: 9px;
		font-weight: 700;
		font-family: monospace;
		letter-spacing: 0.5px;
		padding: 1px 5px;
		border-radius: 4px;
		background: rgba(56, 189, 248, 0.18);
		color: #38bdf8;
		border: 1px solid rgba(56, 189, 248, 0.35);
	}

	.item-meta {
		display: flex;
		align-items: center;
		flex-wrap: wrap;
		gap: 4px;
		font-size: 11px;
		color: #64748b;
		font-family: monospace;
	}

	.sep {
		opacity: 0.5;
	}

	.item-score {
		flex-shrink: 0;
		font-size: 12px;
		font-weight: 800;
		font-family: monospace;
		padding: 3px 7px;
		border-radius: 6px;
		border: 1px solid;
	}

	.item-score.excellent {
		color: #22c55e;
		border-color: rgba(34, 197, 94, 0.4);
		background: rgba(34, 197, 94, 0.1);
	}

	.item-score.good {
		color: #fb923c;
		border-color: rgba(251, 146, 60, 0.4);
		background: rgba(251, 146, 60, 0.1);
	}

	.item-score.poor {
		color: #ef4444;
		border-color: rgba(239, 68, 68, 0.4);
		background: rgba(239, 68, 68, 0.1);
	}

	.item-actions {
		display: flex;
		align-items: center;
		gap: 4px;
		flex-shrink: 0;
	}

	.delete-icon-btn {
		width: 34px;
		height: 34px;
		display: flex;
		align-items: center;
		justify-content: center;
		background: none;
		border: 1px solid transparent;
		border-radius: 7px;
		color: #64748b;
		cursor: pointer;
		transition: all 0.15s ease;
	}

	.delete-icon-btn:hover {
		color: #f87171;
		background: rgba(239, 68, 68, 0.1);
		border-color: rgba(239, 68, 68, 0.25);
	}

	.confirm-delete-btn,
	.cancel-delete-btn {
		font-size: 11px;
		font-weight: 600;
		padding: 5px 8px;
		border-radius: 6px;
		cursor: pointer;
		border: 1px solid;
	}

	.confirm-delete-btn {
		background: rgba(239, 68, 68, 0.2);
		border-color: rgba(239, 68, 68, 0.45);
		color: #fca5a5;
	}

	.cancel-delete-btn {
		background: #0d0f17;
		border-color: #262e42;
		color: #94a3b8;
	}
</style>
