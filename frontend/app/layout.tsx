import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "WACEPAY - Service de paiement",
  description: "Application de gestion de paiements en FCFA",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="fr">
      <body>{children}</body>
    </html>
  );
}
