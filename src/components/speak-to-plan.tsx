import { useEffect, useRef, useState } from "react";
import { useServerFn } from "@tanstack/react-start";
import { Mic, Square, Sparkles, Plus, LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { extractVoiceTask } from "@/lib/voice.functions";
import type { VoiceDraft } from "@/lib/voice-schema";

type Recognition = {
  lang: string; continuous: boolean; interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void; stop: () => void; abort: () => void;
};
type SpeechWindow = Window & {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};

export function SpeakToPlan({ onAdd }: { onAdd: (task: { title: string; category: "Work" | "College" | "Personal"; due: string }) => void }) {
  const [open, setOpen] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [draft, setDraft] = useState<VoiceDraft | null>(null);
  const [listening, setListening] = useState(false);
  const [supported, setSupported] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const recognition = useRef<Recognition | null>(null);
  const generation = useRef(0);
  const extract = useServerFn(extractVoiceTask);

  useEffect(() => {
    const w = window as SpeechWindow;
    setSupported(Boolean(w.SpeechRecognition || w.webkitSpeechRecognition));
    return () => { recognition.current?.abort(); generation.current += 1; };
  }, []);

  function changeOpen(next: boolean) {
    generation.current += 1;
    recognition.current?.abort(); recognition.current = null;
    setListening(false); setBusy(false); setOpen(next);
    if (next) { setTranscript(""); setDraft(null); setError(""); }
  }

  function startListening() {
    const w = window as SpeechWindow;
    const Constructor = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Constructor) return;
    setError("");
    const capture = new Constructor();
    const current = generation.current;
    const prefix = transcript.trim();
    capture.lang = "en-US"; capture.continuous = true; capture.interimResults = true;
    capture.onresult = (event) => {
      if (current !== generation.current) return;
      const text = Array.from(event.results).map((r) => r[0]?.transcript || "").join(" ");
      setTranscript([prefix, text].filter(Boolean).join(" ").slice(0, 4000));
      setDraft(null);
    };
    capture.onerror = (event) => {
      if (current !== generation.current) return;
      setListening(false);
      setError(event.error === "not-allowed" ? "Microphone access was denied. You can type your task below." : "Speech recognition stopped. Your words have been kept; you can continue typing.");
    };
    capture.onend = () => { if (current === generation.current) setListening(false); };
    recognition.current = capture;
    try { capture.start(); setListening(true); }
    catch { setError("The microphone could not start. You can type your task below."); }
  }

  async function review() {
    recognition.current?.stop(); setListening(false); setBusy(true); setError(""); setDraft(null);
    const current = generation.current;
    const date = new Date();
    const pad = (n: number) => String(n).padStart(2, "0");
    const localNow = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
    try {
      const result = await extract({ data: { transcript, localNow, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC" } });
      if (current !== generation.current) return;
      if (result.error) setError(result.error);
      else if (result.draft) setDraft(result.draft);
    } catch { if (current === generation.current) setError("Could not reach AI processing. Your words have been kept."); }
    finally { if (current === generation.current) setBusy(false); }
  }

  return <>
    <Button variant="outline" onClick={() => changeOpen(true)}><Mic aria-hidden="true" />Speak to plan</Button>
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogContent className="voice-panel">
        <DialogTitle>Speak to plan</DialogTitle>
        <DialogDescription>Work, college or personal task</DialogDescription>
        <div className="voice-controls">
          <Button variant={listening ? "secondary" : "outline"} disabled={!supported || busy} onClick={listening ? () => recognition.current?.stop() : startListening}>
            {listening ? <Square aria-hidden="true" /> : <Mic aria-hidden="true" />}{listening ? "Stop listening" : "Start listening"}
          </Button>
          <span role="status" className="voice-status">{listening ? "Listening…" : supported ? "Ready" : "Microphone unavailable — type below"}</span>
        </div>
        <label className="voice-field">Your task details
          <textarea rows={4} maxLength={4000} value={transcript} disabled={busy || listening}
            placeholder="I need to submit my database assignment next Thursday at 8 PM."
            onChange={(e) => { setTranscript(e.target.value); setDraft(null); }} />
        </label>
        {error && <p className="voice-error" role="alert">{error}</p>}
        <Button disabled={busy || !transcript.trim() || listening} onClick={review}>
          {busy ? <LoaderCircle className="motion-safe:animate-spin" aria-hidden="true" /> : <Sparkles aria-hidden="true" />}{busy ? "Preparing task…" : "Review with AI"}
        </Button>
        {draft && <form className="voice-review" onSubmit={(e) => {
          e.preventDefault();
          if (!draft.title.trim() || !draft.category || !draft.dueDate) return;
          onAdd({ title: draft.title.trim(), category: draft.category, due: draft.dueDate + (draft.dueTime ? "T" + draft.dueTime : "") });
          changeOpen(false);
        }}>
          <h3>Review task</h3>
          {draft.question && <p className="voice-status">{draft.question}</p>}
          <label className="voice-field">Task title<input required value={draft.title} maxLength={200} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></label>
          <label className="voice-field">Category<select required value={draft.category || ""} onChange={(e) => setDraft({ ...draft, category: e.target.value as VoiceDraft["category"] })}>
            <option value="" disabled>Choose category</option><option>Work</option><option>College</option><option>Personal</option>
          </select></label>
          <div className="voice-dates">
            <label className="voice-field">Due date<input required type="date" value={draft.dueDate || ""} onChange={(e) => setDraft({ ...draft, dueDate: e.target.value || null })} /></label>
            <label className="voice-field">Due time (optional)<input type="time" value={draft.dueTime || ""} onChange={(e) => setDraft({ ...draft, dueTime: e.target.value || null })} /></label>
          </div>
          <Button type="submit" disabled={!draft.title.trim() || !draft.category || !draft.dueDate}><Plus aria-hidden="true" />Add task</Button>
        </form>}
      </DialogContent>
    </Dialog>
  </>;
}