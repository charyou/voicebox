import { useQueryClient } from '@tanstack/react-query';
import { Eye, FlaskConical, Loader2, Play, TriangleAlert } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { apiClient } from '@/lib/api/client';
import type { GenerationRequest } from '@/lib/api/types';
import type { LanguageCode } from '@/lib/constants/languages';

type OptimizationMode = 'upstream' | 'fast' | 'graph';
type PairStatus = 'queued' | 'loading_model' | 'generating' | 'completed' | 'failed';

interface BlindSample {
  label: 'Sample A' | 'Sample B';
  generationId: string;
  mode: OptimizationMode;
  status: PairStatus;
  error?: string;
  runtimeEvents: string[];
}

interface StatusEvent {
  status: PairStatus | 'not_found';
  error?: string;
  runtime_events?: string[];
}

interface BlindABTestProps {
  profileId: string | null;
  text: string;
  language: LanguageCode;
  seed?: number;
  modelSize?: '1.7B' | '0.6B';
  disabled?: boolean;
}

const MODES: Array<{ value: OptimizationMode; label: string }> = [
  { value: 'upstream', label: 'Upstream' },
  { value: 'fast', label: 'Fast' },
  { value: 'graph', label: 'Graph' },
];

export function BlindABTest({
  profileId,
  text,
  language,
  seed,
  modelSize = '1.7B',
  disabled = false,
}: BlindABTestProps) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [firstMode, setFirstMode] = useState<OptimizationMode>('upstream');
  const [secondMode, setSecondMode] = useState<OptimizationMode>('graph');
  const [samples, setSamples] = useState<BlindSample[]>([]);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isPlayingPair, setIsPlayingPair] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const sourcesRef = useRef<EventSource[]>([]);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    return () => {
      for (const source of sourcesRef.current) source.close();
      audioRef.current?.pause();
    };
  }, []);

  const updateSample = (generationId: string, update: Partial<BlindSample>) => {
    setSamples((current) =>
      current.map((sample) =>
        sample.generationId === generationId ? { ...sample, ...update } : sample,
      ),
    );
  };

  const monitor = (generationId: string) =>
    new Promise<void>((resolve) => {
      const source = new EventSource(apiClient.getGenerationStatusUrl(generationId));
      sourcesRef.current.push(source);
      source.onmessage = (event) => {
        const data = JSON.parse(event.data) as StatusEvent;
        const status = data.status === 'not_found' ? 'failed' : data.status;
        updateSample(generationId, {
          status,
          error: data.error,
          runtimeEvents: data.runtime_events ?? [],
        });
        if (status === 'completed' || status === 'failed') {
          source.close();
          resolve();
        }
      };
      source.onerror = () => {
        source.close();
        updateSample(generationId, {
          status: 'failed',
          error: 'Lost the generation status connection.',
        });
        resolve();
      };
    });

  const generatePair = async () => {
    if (!profileId || !text.trim() || firstMode === secondMode) return;
    setIsGenerating(true);
    setRevealed(false);
    setSamples([]);
    for (const source of sourcesRef.current) source.close();
    sourcesRef.current = [];

    const pairSeed = seed ?? Math.floor(Math.random() * 2_147_483_647);
    const request = (mode: OptimizationMode): GenerationRequest => ({
      profile_id: profileId,
      text,
      language,
      seed: pairSeed,
      model_size: modelSize,
      engine: 'qwen',
      optimization_mode: mode,
    });

    try {
      // /generate only enqueues work; the existing backend queue executes both
      // requests serially and preserves the same profile/reference and seed.
      const executionModes =
        Math.random() < 0.5 ? [firstMode, secondMode] : [secondMode, firstMode];
      const first = await apiClient.generateSpeech(request(executionModes[0]));
      const second = await apiClient.generateSpeech(request(executionModes[1]));
      const randomized =
        Math.random() < 0.5
          ? [
              { response: first, mode: executionModes[0] },
              { response: second, mode: executionModes[1] },
            ]
          : [
              { response: second, mode: executionModes[1] },
              { response: first, mode: executionModes[0] },
            ];
      setSamples(
        randomized.map(({ response, mode }, index) => ({
          label: index === 0 ? 'Sample A' : 'Sample B',
          generationId: response.id,
          mode,
          status: response.status === 'failed' ? 'failed' : 'queued',
          error: response.error,
          runtimeEvents: response.runtime_events ?? [],
        })),
      );
      await Promise.all([monitor(first.id), monitor(second.id)]);
      await queryClient.refetchQueries({ queryKey: ['history'] });
    } catch (error) {
      setSamples([
        {
          label: 'Sample A',
          generationId: '',
          mode: firstMode,
          status: 'failed',
          error: error instanceof Error ? error.message : 'Could not start the blind comparison.',
          runtimeEvents: [],
        },
      ]);
    } finally {
      setIsGenerating(false);
    }
  };

  const playBackToBack = () => {
    const playable = samples.filter((sample) => sample.status === 'completed');
    if (playable.length !== 2) return;
    audioRef.current?.pause();
    setIsPlayingPair(true);
    let index = 0;
    const playNext = () => {
      if (index >= playable.length) {
        audioRef.current = null;
        setIsPlayingPair(false);
        return;
      }
      const audio = new Audio(apiClient.getAudioUrl(playable[index].generationId));
      audioRef.current = audio;
      index += 1;
      audio.onended = playNext;
      audio.onerror = playNext;
      void audio.play().catch(playNext);
    };
    playNext();
  };

  const canGenerate = !!profileId && !!text.trim() && firstMode !== secondMode && !isGenerating;
  const pairComplete = samples.length === 2 && samples.every((s) => s.status === 'completed');

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          disabled={disabled}
          className="h-10 w-10 rounded-full bg-card border border-border"
          aria-label="Open blind A/B comparison"
          title="Blind A/B comparison"
        >
          <FlaskConical className="h-4 w-4" />
        </Button>
      </DialogTrigger>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Blind mode comparison</DialogTitle>
          <DialogDescription>
            Generates the same text, seed, and saved voice reference twice. Playback order is
            randomized and mode names stay hidden until you reveal them.
          </DialogDescription>
        </DialogHeader>

        <div className="grid grid-cols-2 gap-3">
          <ModeSelect label="Mode 1" value={firstMode} onChange={setFirstMode} />
          <ModeSelect label="Mode 2" value={secondMode} onChange={setSecondMode} />
        </div>
        {firstMode === secondMode && (
          <p className="text-sm text-destructive">Choose two different modes.</p>
        )}

        {samples.length > 0 && (
          <div className="grid grid-cols-2 gap-3">
            {samples.map((sample) => {
              const hasFallback = sample.runtimeEvents.some((event) =>
                event.toLowerCase().includes('fallback'),
              );
              const hasDeviceEvent = sample.runtimeEvents.some((event) =>
                event.toLowerCase().includes('device event'),
              );
              return (
                <div
                  key={`${sample.label}-${sample.generationId}`}
                  className="rounded-lg border p-3 space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium">{sample.label}</span>
                    <span className="text-xs text-muted-foreground">
                      {sample.status.replace('_', ' ')}
                    </span>
                  </div>
                  {sample.status === 'completed' ? (
                    // Generated speech exactly follows the visible source text;
                    // no timed WebVTT track exists for these local test clips.
                    // biome-ignore lint/a11y/useMediaCaption: transcript is the dialog's source text
                    <audio
                      className="w-full"
                      controls
                      preload="none"
                      src={apiClient.getAudioUrl(sample.generationId)}
                    />
                  ) : sample.status === 'failed' ? (
                    <p className="text-sm text-destructive">
                      {sample.error || 'Generation failed.'}
                    </p>
                  ) : (
                    <Loader2 className="h-5 w-5 animate-spin text-accent" />
                  )}
                  {(hasFallback || hasDeviceEvent) && (
                    <div className="flex items-start gap-2 text-sm text-amber-600">
                      <TriangleAlert className="h-4 w-4 mt-0.5 shrink-0" />
                      <span>
                        {hasDeviceEvent
                          ? 'A device event occurred.'
                          : 'This request used a fallback.'}
                        {revealed && ` ${sample.runtimeEvents.join(' ')}`}
                      </span>
                    </div>
                  )}
                  {revealed && <p className="text-xs text-muted-foreground">Mode: {sample.mode}</p>}
                </div>
              );
            })}
          </div>
        )}

        <DialogFooter className="sm:justify-between">
          <div className="flex gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={playBackToBack}
              disabled={!pairComplete || isPlayingPair}
            >
              {isPlayingPair ? (
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              ) : (
                <Play className="mr-2 h-4 w-4" />
              )}
              Play back-to-back
            </Button>
            <Button
              type="button"
              variant="outline"
              onClick={() => setRevealed(true)}
              disabled={!samples.length || revealed}
            >
              <Eye className="mr-2 h-4 w-4" />
              Reveal modes
            </Button>
          </div>
          <Button type="button" onClick={generatePair} disabled={!canGenerate}>
            {isGenerating && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            Generate blind pair
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ModeSelect({
  label,
  value,
  onChange,
}: {
  label: string;
  value: OptimizationMode;
  onChange: (value: OptimizationMode) => void;
}) {
  return (
    <div className="space-y-1 text-sm">
      <span className="font-medium">{label}</span>
      <Select value={value} onValueChange={(next) => onChange(next as OptimizationMode)}>
        <SelectTrigger aria-label={label}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {MODES.map((mode) => (
            <SelectItem key={mode.value} value={mode.value}>
              {mode.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
