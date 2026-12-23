import type { Metadata } from "next";
import "./styles.css";
export const metadata: Metadata = { title: "Simple Login", description: "A simple login application" };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
