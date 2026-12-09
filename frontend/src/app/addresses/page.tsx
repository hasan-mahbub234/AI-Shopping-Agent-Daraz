import { AddressBook } from "@/components/AddressBook";

export default function AddressesPage() {
  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="mb-1 text-2xl font-semibold tracking-tight">Addresses</h1>
      <p className="mb-6 text-sm text-zinc-500">
        The agent types the chosen address into checkout (shipping and billing). Card details are
        never stored here: payment goes through Google Pay or Stripe, and you confirm it there.
      </p>
      <AddressBook />
    </div>
  );
}
