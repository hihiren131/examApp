import type { Metadata } from "next";
import "./styles.css";
export const metadata: Metadata = { title: "examApp", description: "Student examination and practice portal" };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
