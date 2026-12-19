<script lang="ts">
	import { api, setAuthToken } from '$lib/api';
	import type { AuthResponse, AuthUser } from '$lib/types';

	interface Props {
		onAuthenticated: (user: AuthUser) => void;
		onClose: () => void;
		initialMode?: 'login' | 'register';
	}

	let { onAuthenticated, onClose, initialMode = 'login' }: Props = $props();

	let mode = $state<'login' | 'register'>('login');
	let username = $state('');
	let password = $state('');
	let submitting = $state(false);
	let error = $state<string | null>(null);

	$effect(() => {
		mode = initialMode;
	});

	async function handleSubmit(e: Event) {
		e.preventDefault();
		error = null;

		const cleanUser = username.trim();
		if (cleanUser.length < 2) {
			error = 'Username must be at least 2 characters';
			return;
		}
		if (password.length < 4) {
			error = 'Password must be at least 4 characters';
			return;
		}

		submitting = true;
		try {
			const endpoint = mode === 'login' ? '/auth/login' : '/auth/register';
			const res = await api.post<AuthResponse>(endpoint, {
				username: cleanUser,
				password
			});
			setAuthToken(res.data.token);
			onAuthenticated(res.data.user);
		} catch (err: any) {
			error = err?.response?.data?.detail || err?.message || 'Authentication failed';
		} finally {
			submitting = false;
		}
	}
</script>

<!-- svelte-ignore a11y_click_events_have_key_events -->
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="auth-backdrop" onclick={onClose}>
	<div
		class="auth-card"
		role="dialog"
		tabindex="-1"
		aria-modal="true"
		aria-labelledby="auth-modal-title"
		onclick={(e) => e.stopPropagation()}
	>
		<div class="auth-header">
			<div>
				<span class="auth-tag">ACCOUNT</span>
				<h3 id="auth-modal-title" class="auth-title">
					{mode === 'login' ? 'Sign In' : 'Create Account'}
				</h3>
			</div>
			<button type="button" class="auth-close" onclick={onClose} aria-label="Close">×</button>
		</div>

		<p class="auth-subtitle">
			Just a username and password to save and reopen your sessions on any device.
		</p>

		<div class="auth-tabs" role="tablist">
			<button
				type="button"
				class="auth-tab"
				class:active={mode === 'login'}
				role="tab"
				aria-selected={mode === 'login'}
				onclick={() => {
					mode = 'login';
					error = null;
				}}
			>
				Login
			</button>
			<button
				type="button"
				class="auth-tab"
				class:active={mode === 'register'}
				role="tab"
				aria-selected={mode === 'register'}
				onclick={() => {
					mode = 'register';
					error = null;
				}}
			>
				New Account
			</button>
		</div>

		{#if error}
			<div class="auth-error" role="alert">{error}</div>
		{/if}

		<form class="auth-form" onsubmit={handleSubmit}>
			<label class="auth-field">
				<span>Username</span>
				<input
					type="text"
					bind:value={username}
					placeholder="yourname"
					autocomplete="username"
					autocapitalize="none"
					spellcheck="false"
					required
				/>
			</label>

			<label class="auth-field">
				<span>Password</span>
				<input
					type="password"
					bind:value={password}
					placeholder="••••••"
					autocomplete={mode === 'login' ? 'current-password' : 'new-password'}
					required
				/>
			</label>

			<button type="submit" class="auth-submit" disabled={submitting}>
				{#if submitting}
					<span class="auth-spinner"></span>
					<span>{mode === 'login' ? 'Signing in...' : 'Creating...'}</span>
				{:else}
					<span>{mode === 'login' ? 'Login' : 'Create Account'}</span>
				{/if}
			</button>
		</form>
	</div>
</div>

<style>
	.auth-backdrop {
		position: fixed;
		inset: 0;
		z-index: 120;
		background: rgba(0, 0, 0, 0.74);
		backdrop-filter: blur(8px);
		-webkit-backdrop-filter: blur(8px);
		display: flex;
		align-items: center;
		justify-content: center;
		padding: 20px;
	}

	.auth-card {
		width: 100%;
		max-width: 390px;
		background: #11131a;
		border: 1px solid #1e2436;
		border-radius: 16px;
		padding: 24px;
		display: flex;
		flex-direction: column;
		gap: 14px;
		box-shadow: 0 20px 50px rgba(0, 0, 0, 0.65);
	}

	.auth-header {
		display: flex;
		align-items: flex-start;
		justify-content: space-between;
		gap: 12px;
	}

	.auth-tag {
		font-size: 10px;
		font-weight: 700;
		letter-spacing: 1.5px;
		color: #38bdf8;
	}

	.auth-title {
		margin: 2px 0 0;
		font-size: 20px;
		font-weight: 700;
		color: #f8fafc;
	}

	.auth-close {
		background: none;
		border: none;
		color: #94a3b8;
		font-size: 26px;
		line-height: 1;
		padding: 2px 6px;
		cursor: pointer;
	}

	.auth-close:hover {
		color: #fff;
	}

	.auth-subtitle {
		margin: 0;
		font-size: 12.5px;
		color: #94a3b8;
		line-height: 1.45;
	}

	.auth-tabs {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 6px;
		padding: 4px;
		background: #0d0f17;
		border: 1px solid #1e2029;
		border-radius: 9px;
	}

	.auth-tab {
		padding: 8px 10px;
		border-radius: 6px;
		border: none;
		background: transparent;
		color: #94a3b8;
		font-size: 12.5px;
		font-weight: 700;
		cursor: pointer;
		transition: all 0.15s ease;
	}

	.auth-tab.active {
		background: #1a2234;
		color: #f8fafc;
	}

	.auth-error {
		padding: 9px 12px;
		border-radius: 8px;
		background: rgba(239, 68, 68, 0.14);
		border: 1px solid rgba(239, 68, 68, 0.35);
		color: #fca5a5;
		font-size: 12.5px;
	}

	.auth-form {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}

	.auth-field {
		display: flex;
		flex-direction: column;
		gap: 6px;
		font-size: 12px;
		font-weight: 600;
		color: #cbd5e1;
	}

	.auth-field input {
		width: 100%;
		padding: 11px 12px;
		border-radius: 9px;
		border: 1px solid #242b3d;
		background: #0b0d14;
		color: #f8fafc;
		font-size: 16px;
		outline: none;
		transition: border-color 0.15s ease;
	}

	.auth-field input:focus {
		border-color: #38bdf8;
	}

	.auth-submit {
		margin-top: 4px;
		width: 100%;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		gap: 8px;
		padding: 12px 16px;
		border-radius: 9px;
		border: none;
		background: #38bdf8;
		color: #090a0f;
		font-size: 14px;
		font-weight: 700;
		cursor: pointer;
		transition: all 0.15s ease;
	}

	.auth-submit:hover:not(:disabled) {
		background: #25b4f4;
	}

	.auth-submit:disabled {
		opacity: 0.65;
		cursor: not-allowed;
	}

	.auth-spinner {
		width: 14px;
		height: 14px;
		border: 2px solid rgba(0, 0, 0, 0.25);
		border-top-color: #000;
		border-radius: 50%;
		animation: spin 0.6s linear infinite;
	}

	@keyframes spin {
		to { transform: rotate(360deg); }
	}

	@media (max-width: 640px) {
		.auth-backdrop {
			align-items: flex-end;
			padding: 0;
		}
		.auth-card {
			max-width: none;
			border-radius: 18px 18px 0 0;
			padding: 20px 18px calc(24px + var(--safe-bottom));
		}
	}
</style>
