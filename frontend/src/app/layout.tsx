import type { Metadata } from "next";
import { headers } from "next/headers";
import { Suspense } from "react";
import { AuthProvider } from "@/components/auth/auth-provider";
import "./globals.css";

export const metadata: Metadata = {
  title: "SYNTHFORGE | Synthetic Data & Privacy Evaluation Platform",
  description:
    "Upload datasets, profile data quality, preprocess, synthesize tabular data, and evaluate statistical fidelity.",
};

async function NonceDynamicShell({ children }: { children: React.ReactNode }) {
  await headers();
  return <>{children}</>;
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased astrowind-theme">
        <Suspense fallback={null}>
          <NonceDynamicShell>
            <AuthProvider>{children}</AuthProvider>
          </NonceDynamicShell>
        </Suspense>
      </body>
    </html>
  );
}
