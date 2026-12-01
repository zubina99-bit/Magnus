import { z } from "zod";

export const voiceInputSchema = z.object({
  transcript: z.string().trim().min(1).max(4000),
  localNow: z.string().min(10).max(40),
  timezone: z.string().min(1).max(100),
});

export const draftSchema = z.object({
  title: z.string(),
  category: z.enum(["Work", "College", "Personal"]).nullable(),
  dueDate: z.string().nullable(),
  dueTime: z.string().nullable(),
  question: z.string().nullable(),
}).strict();

export type VoiceDraft = z.infer<typeof draftSchema>;

export function validateDraft(value: VoiceDraft): VoiceDraft {
  const dueDate = value.dueDate;
  if (dueDate && (!/^\d{4}-\d{2}-\d{2}$/.test(dueDate) ||
      new Date(dueDate + "T12:00:00Z").toISOString().slice(0, 10) !== dueDate)) {
    throw new Error("AI returned an invalid date. Please review your task details again.");
  }
  if (value.dueTime && !/^([01]\d|2[0-3]):[0-5]\d$/.test(value.dueTime)) {
    throw new Error("AI returned an invalid time. Please review your task details again.");
  }
  return { ...value, title: value.title.trim().slice(0, 200) };
}