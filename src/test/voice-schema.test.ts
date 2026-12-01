import { describe, expect, it } from "vitest";
import { draftSchema, validateDraft, voiceInputSchema } from "../lib/voice-schema";

describe("voice task drafts", () => {
  it("accepts Work, College and Personal categories only", () => {
    for (const category of ["Work", "College", "Personal"]) {
      expect(draftSchema.parse({ title: "Task", category, dueDate: null, dueTime: null, question: null }).category).toBe(category);
    }
    expect(draftSchema.safeParse({ title: "Task", category: "Other", dueDate: null, dueTime: null, question: null }).success).toBe(false);
  });
  it("preserves a date-only deadline without inventing a time", () => {
    expect(validateDraft({ title: "Assignment", category: "College", dueDate: "2026-11-26", dueTime: null, question: null }).dueTime).toBeNull();
  });
  it("rejects impossible dates and times", () => {
    expect(() => validateDraft({ title: "Task", category: "Work", dueDate: "2026-02-30", dueTime: null, question: null })).toThrow();
    expect(() => validateDraft({ title: "Task", category: "Work", dueDate: null, dueTime: "25:00", question: null })).toThrow();
  });
  it("rejects blank task transcripts", () => {
    expect(voiceInputSchema.safeParse({ transcript: "  ", localNow: "2026-11-20T14:19", timezone: "America/Chicago" }).success).toBe(false);
  });
});