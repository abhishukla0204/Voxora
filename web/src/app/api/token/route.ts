import { NextRequest, NextResponse } from "next/server";
import { AccessToken } from "livekit-server-sdk";
import { RoomAgentDispatch, RoomConfiguration } from "@livekit/protocol";

export const revalidate = 0;

interface TokenRequestBody {
  role?: string;
  focus?: string;
  difficulty?: string;
  resumeSummary?: string;
  resumeText?: string;
}

const MAX_RESUME_CHARS = 8000;

export async function POST(req: NextRequest) {
  const apiKey = process.env.LIVEKIT_API_KEY;
  const apiSecret = process.env.LIVEKIT_API_SECRET;
  const livekitUrl = process.env.LIVEKIT_URL;
  const agentName = (process.env.LIVEKIT_AGENT_NAME || "voxora").trim();

  if (!apiKey || !apiSecret || !livekitUrl) {
    return NextResponse.json(
      {
        error:
          "LiveKit credentials are missing. Copy web/.env.local.example to web/.env.local and set LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET.",
      },
      { status: 500 },
    );
  }

  let body: TokenRequestBody = {};
  try {
    body = (await req.json()) as TokenRequestBody;
  } catch {
    body = {};
  }

  const role = (body.role || "AI/ML Engineer").slice(0, 120);
  const focus = (body.focus || "").slice(0, 300);
  const difficulty = ["foundational", "intermediate", "advanced"].includes(
    (body.difficulty || "").toLowerCase(),
  )
    ? (body.difficulty as string).toLowerCase()
    : "intermediate";
  const resumeText = (body.resumeText || body.resumeSummary || "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, MAX_RESUME_CHARS);

  const rand = crypto.randomUUID().slice(0, 8);
  const roomName = `voxora-${rand}`;
  const identity = `candidate-${rand}`;

  const metadata = JSON.stringify({
    role,
    focus,
    difficulty,
    resume_text: resumeText,
  });

  const at = new AccessToken(apiKey, apiSecret, {
    identity,
    name: "Candidate",
    ttl: "45m",
  });

  at.addGrant({
    roomJoin: true,
    room: roomName,
    canPublish: true,
    canSubscribe: true,
    canPublishData: true,
  });

  at.roomConfig = new RoomConfiguration({
    agents: [
      new RoomAgentDispatch({
        agentName,
        metadata,
      }),
    ],
  });

  const participantToken = await at.toJwt();

  return NextResponse.json({
    serverUrl: livekitUrl,
    roomName,
    participantToken,
    agentName,
  });
}
