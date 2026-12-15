import "./globals.css";

export const metadata = {
  title: "No Talk Only Food",
  description: "Chat-based cafe experience",
};

export const viewport = {
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
  themeColor: "#FAF6F0",
};

// Root layout: loads the design-system fonts (Fraunces, Inter, JetBrains Mono) and the cream canvas
export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500;600&display=swap"
        />
      </head>
      <body className="min-h-screen bg-cream text-espresso font-body antialiased">{children}</body>
    </html>
  );
}
