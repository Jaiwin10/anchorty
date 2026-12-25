import { ApiError } from './types'

const WORDS: Record<string, string> = {
  offline: 'We can’t reach Anchorty right now. Check your connection and try again.',
  server_unreachable: 'Anchorty isn’t answering right now. Try again in a minute.',
  too_fast: 'That was a lot at once. Wait a minute and try again.',
  key_needed: 'Add an AI key first.',
  nothing_changed: 'Nothing has changed since the last test.',
  key_refused: 'The provider didn’t accept this key. Check that you copied all of it and that it’s still active.',
  provider_unavailable: 'The AI provider isn’t answering right now. Try again in a minute.',
  sign_in_needed: 'Sign in to use a free build, or add your own key.',
  free_build_used: 'You’ve used your free build. Add your own key to carry on.',
  free_build_all_taken: 'Today’s free builds are all taken. Try again tomorrow, or add your own key.',
  too_many_agents: 'You have as many agents as you can keep. Delete one first.',
  too_many_keys: 'An agent can have up to 10 keys. Remove one first.',
  still_answering: 'It’s still working on the answer. Try again in a moment.',
  no_session: 'You’re signed out. Sign in again to carry on.',
  sign_in_off: 'Signing in isn’t set up on this site.',
  daily_limit: 'This agent has answered as much as it may today. Try again tomorrow.',
  unavailable: 'This agent can’t answer right now. Try again later.',
  key_waits: 'Your key is saved. This agent can switch to it once its test is over.',
  interrupted: 'It may not have gone through.',
  not_in_files: 'Your files don’t say this. Use their wording, or add a file that does.',
  allowance_used_up: 'Your AI key has used up its allowance for now.',
  free_chats_used_up: 'Today’s free messages are used up. Add your own key to carry on.',
  model_answer_unusable: 'The AI gave an answer that couldn’t be used. Try asking again.',
  no_draft_yet: 'There’s no draft to talk to yet.',
  not_tested_yet: 'It hasn’t finished a test yet.',
  too_many_corrections: 'That’s as many corrections as one agent can hold. Remove one first.',
  too_large: 'This file is too large.',
  storage_full: 'This site has no room for more files right now. Try again later.',
  too_many_files: 'That’s as many files as one agent can have.',
  no_files: 'Add at least one file with text in it.',
  not_found: 'This agent doesn’t exist any more, or it isn’t yours.',
  wrong_stage: 'This agent has moved on, so that can’t be changed now.',
  invalid_input: 'Something here isn’t valid. Check what you typed and try again.',
}

/** One plain sentence for anything that can go wrong. */
export const sentence = (e: unknown): string => (e instanceof ApiError && WORDS[e.code]) || 'Something went wrong on our side. Try again.'
export const codeOf = (e: unknown): string => (e instanceof ApiError ? e.code : 'unknown')
