import { ChromeAccountPicker } from "@/components/ChromeAccountPicker";
import { PageHeader } from "@/components/PageHeader";

export default function AccountPage() {
  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Account">
        Which Google account the agent shops with: it uses that account&apos;s Daraz login, and
        picks it when Daraz offers &quot;Continue with Google&quot;. The agent never types a password.
      </PageHeader>
      <ChromeAccountPicker />
    </div>
  );
}
