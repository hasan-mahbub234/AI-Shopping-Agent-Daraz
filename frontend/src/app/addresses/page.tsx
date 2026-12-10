import { AddressBook } from "@/components/AddressBook";
import { PageHeader } from "@/components/PageHeader";

export default function AddressesPage() {
  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Addresses">
        The agent fills Daraz&apos;s delivery form from the chosen address the first time; Daraz
        then remembers it. Orders are paid with Cash on Delivery, so no card details are stored.
      </PageHeader>
      <AddressBook />
    </div>
  );
}
