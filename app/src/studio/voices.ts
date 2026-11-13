import type { ModelStatus, Profile } from './types';

export type StudioVoiceEngine = 'qwen' | 'qwen_custom_voice' | 'kokoro';
export type QwenModelSize = '1.7B' | '0.6B';

export function isClonedVoice(profile: Profile): boolean {
  return (profile.voice_type || 'cloned') === 'cloned';
}

export function voiceEngine(profile: Profile): StudioVoiceEngine | null {
  if (isClonedVoice(profile)) return 'qwen';
  if (profile.voice_type !== 'preset') return null;
  return profile.preset_engine === 'qwen_custom_voice' || profile.preset_engine === 'kokoro'
    ? profile.preset_engine
    : null;
}

export function voiceKindLabel(profile: Profile): string {
  if (isClonedVoice(profile)) return profile.origin?.kind === 'voice_design' ? 'Designed voice' : 'Reference clone';
  if (profile.preset_engine === 'qwen_custom_voice') return 'Qwen preset';
  if (profile.preset_engine === 'kokoro') return 'Kokoro preset';
  return profile.voice_type === 'designed' ? 'Design draft' : 'Preset voice';
}

export function engineLabel(engine: string | null | undefined): string {
  if (engine === 'qwen') return 'Qwen3-TTS Base';
  if (engine === 'qwen_custom_voice') return 'Qwen3-TTS CustomVoice';
  if (engine === 'qwen_voice_design') return 'Qwen3-TTS VoiceDesign';
  if (engine === 'kokoro') return 'Kokoro';
  return engine || 'Unknown engine';
}

export function qwenModelName(engine: StudioVoiceEngine, size: QwenModelSize): string | null {
  if (engine === 'qwen') return `qwen-tts-${size}`;
  if (engine === 'qwen_custom_voice') return `qwen-custom-voice-${size}`;
  return null;
}

export function installedQwenSizes(engine: StudioVoiceEngine, models: ModelStatus[] | null): QwenModelSize[] {
  if (!models) return ['1.7B'];
  return (['1.7B', '0.6B'] as const).filter((size) =>
    models.some((model) => model.model_name === qwenModelName(engine, size) && model.downloaded),
  );
}

export function qwenModelStatus(models: ModelStatus[] | null, engine: StudioVoiceEngine, size: QwenModelSize): ModelStatus | null {
  return models?.find((model) => model.model_name === qwenModelName(engine, size)) || null;
}
