import { NextResponse } from 'next/server';

/**
 * Frontend liveness probe.
 *
 * Deliberately does not call the backend: this endpoint answers "is the Next.js
 * server up", and coupling it to the API would make the web container unhealthy
 * during an API restart, causing an unnecessary restart loop.
 */
export const dynamic = 'force-dynamic';

export function GET() {
  return NextResponse.json({ status: 'ok', service: 'web' });
}
