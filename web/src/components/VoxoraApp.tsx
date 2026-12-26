"use client";

import { useState } from "react";
import {
  Difficulty,
  InterviewScorecard,
  LatencySummary,
  TrackPreset,
  TranscriptEntry,
} from "@/lib/types";
import { InterviewRoom } from "./InterviewRoom";
import { Lobby } from "./Lobby";
import { ScorecardView } from "./ScorecardView";

type AppView = "lobby" | "room" | "scorecard";

interface RoomSession {
  serverUrl: string;
  token: string;
  trackLabel: string;
  difficulty: Difficulty;
}

export function VoxoraApp() {
  const [view, setView] = useState<AppView>("lobby");
  const [isStarting, setIsStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [session, setSession] = useState<RoomSession | null>(null);
  const [scorecard, setScorecard] = useState<InterviewScorecard | null>(null);
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([]);
  const [latencySummary, setLatencySummary] = useState<LatencySummary | null>(null);

  const handleStart = async ({
    track,
    difficulty,
    resumeSummary,
  }: {
    track: TrackPreset;
    difficulty: Difficulty;
    resumeSummary: string;
  }) => {
    setError(null);
    setIsStarting(true);
    try {
      const resp = await fetch("/api/token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role: track.role,
          focus: track.focus,
          difficulty,
          resumeSummary,
        }),
      });
      const data = (await resp.json()) as {
        serverUrl?: string;
        participantToken?: string;
        error?: string;
      };
      if (!resp.ok || !data.serverUrl || !data.participantToken) {
        throw new Error(data.error || "Failed to initialize LiveKit session.");
      }
      setSession({
        serverUrl: data.serverUrl,
        token: data.participantToken,
        trackLabel: track.label,
        difficulty,
      });
      setScorecard(null);
      setTranscript([]);
      setLatencySummary(null);
      setView("room");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start interview.");
    } finally {
      setIsStarting(false);
    }
  };

  const handleComplete = (result: {
    scorecard: InterviewScorecard | null;
    transcript: TranscriptEntry[];
    latencySummary: LatencySummary | null;
  }) => {
    setScorecard(result.scorecard);
    setTranscript(result.transcript);
    setLatencySummary(result.latencySummary);
    setSession(null);
    setView("scorecard");
  };

  const handleRestart = () => {
    setError(null);
    setSession(null);
    setView("lobby");
  };

  if (view === "room" && session) {
    return (
      <InterviewRoom
        serverUrl={session.serverUrl}
        token={session.token}
        trackLabel={session.trackLabel}
        initialDifficulty={session.difficulty}
        onComplete={handleComplete}
      />
    );
  }

  if (view === "scorecard") {
    return (
      <ScorecardView
        scorecard={scorecard}
        transcript={transcript}
        latencySummary={latencySummary}
        onRestart={handleRestart}
      />
    );
  }

  return <Lobby onStart={handleStart} isStarting={isStarting} error={error} />;
}
