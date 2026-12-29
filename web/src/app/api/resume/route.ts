import { NextRequest, NextResponse } from "next/server";
import { extractText, getDocumentProxy } from "unpdf";

export const runtime = "nodejs";
export const revalidate = 0;

const MAX_FILE_BYTES = 4 * 1024 * 1024; // 4 MB
const MIN_TEXT_CHARS = 120;
const MAX_OUTPUT_CHARS = 8000; // Stays comfortably inside LiveKit dispatch metadata limits

export async function POST(req: NextRequest) {
  try {
    const formData = await req.formData();
    const file = formData.get("file");

    if (!file || !(file instanceof Blob)) {
      return NextResponse.json(
        { error: "Please select a valid PDF file." },
        { status: 400 },
      );
    }

    const filename =
      "name" in file && typeof file.name === "string" ? file.name : "resume.pdf";
    const isPdf =
      file.type === "application/pdf" || filename.toLowerCase().endsWith(".pdf");
    if (!isPdf) {
      return NextResponse.json(
        { error: "Only PDF files are supported. You can also paste your resume text below." },
        { status: 400 },
      );
    }

    if (file.size === 0 || file.size > MAX_FILE_BYTES) {
      return NextResponse.json(
        {
          error:
            file.size === 0
              ? "That PDF file is empty."
              : "PDF exceeds the 4 MB limit. Please paste your resume text below instead.",
        },
        { status: 400 },
      );
    }

    const data = new Uint8Array(await file.arrayBuffer());
    const pdf = await getDocumentProxy(data);

    try {
      const { totalPages, text } = await extractText(pdf, { mergePages: true });
      const rawText = Array.isArray(text) ? text.join("\n") : String(text || "");
      const normalized = rawText.replace(/\s+/g, " ").trim();

      if (normalized.length < MIN_TEXT_CHARS) {
        return NextResponse.json(
          {
            error:
              "This PDF looks scanned or image-based (no selectable text found). Please upload a text-based PDF or paste your resume text below.",
            code: "SCANNED_OR_EMPTY_PDF",
          },
          { status: 422 },
        );
      }

      const truncated = normalized.length > MAX_OUTPUT_CHARS;
      const finalText = normalized.slice(0, MAX_OUTPUT_CHARS);

      return NextResponse.json({
        filename,
        totalPages,
        charCount: finalText.length,
        truncated,
        text: finalText,
      });
    } finally {
      await pdf.loadingTask.destroy();
    }
  } catch (err) {
    const message = err instanceof Error ? err.message : "";
    const isPassword = /password|encrypted/i.test(message);
    return NextResponse.json(
      {
        error: isPassword
          ? "This PDF is password-protected. Please remove the password or paste your resume text below."
          : "Could not read that PDF. Please try a text-based PDF or paste your resume text below.",
      },
      { status: 422 },
    );
  }
}
