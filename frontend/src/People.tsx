import { useCallback, useEffect, useState } from "react";
import { api, type User } from "./api";
import { Dialog } from "./Dialog";
import { TimezoneSelect } from "./TimezoneSelect";
import { cn } from "./ui";
import { Bidi } from "./visuals";

const emptyForm = {
  display_name: "",
  username: "",
  password: "",
  role: "reader",
  disabled: false,
  timezone: "UTC",
};

export function People({
  selfId,
  onError,
  onSelf,
}: {
  selfId: string;
  onError: (error: unknown) => void;
  onSelf: (user: User) => void;
}) {
  const [people, setPeople] = useState<User[]>([]),
    [form, setForm] = useState(emptyForm),
    [editing, setEditing] = useState<User | null>(null),
    [removing, setRemoving] = useState<User | null>(null),
    [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setPeople(await api<User[]>("/users"));
  }, []);
  useEffect(() => {
    load().catch(onError);
  }, [load, onError]);

  function close() {
    setEditing(null);
    setForm(emptyForm);
  }

  return (
    <section className={cn("surface")}>
      <div className={cn("section-heading")}>
        <div>
          <p className={cn("subtle")}>
            Only an administrator can add, change, or remove accounts.
          </p>
        </div>
        <button
          className={cn("button")}
          onClick={() => {
            setForm(emptyForm);
            setEditing({ id: "", username: "", role: "reader" });
          }}
        >
          Add person
        </button>
      </div>
      <ul className="m-0 grid list-none p-0">
        {people.map((person) => (
          <li
            key={person.id}
            className="grid items-center gap-3 border-t border-line py-3 sm:grid-cols-[minmax(0,1fr)_auto]"
          >
            <div className="min-w-0">
              <strong>
                <Bidi text={person.profile?.display_name || person.username} />
              </strong>
              <span className={cn("tag") + " ms-2"}>{person.role}</span>
              {person.disabled && <span className={cn("tag") + " ms-2"}>Disabled</span>}
              <small className="mt-1 block">
                <bdi dir="ltr">{person.username}</bdi>
                {" · "}
                {person.profile?.timezone}
              </small>
            </div>
            <div className={cn("row-actions")}>
              <button
                className={cn("text-button quiet")}
                onClick={() => {
                  setEditing(person);
                  setForm({
                    display_name: person.profile?.display_name || "",
                    username: person.username,
                    password: "",
                    role: person.role,
                    disabled: Boolean(person.disabled),
                    timezone: person.profile?.timezone || "UTC",
                  });
                }}
              >
                Edit
              </button>
              <button
                className={cn("text-button failure")}
                disabled={person.id === selfId}
                aria-label={
                  person.id === selfId
                    ? "You cannot remove your own signed-in account"
                    : "Remove " + person.username
                }
                title={
                  person.id === selfId
                    ? "You cannot remove your own signed-in account"
                    : undefined
                }
                onClick={() => setRemoving(person)}
              >
                Remove
              </button>
            </div>
          </li>
        ))}
      </ul>
      {editing && (
        <Dialog
          title={editing.id ? "Edit person" : "Add person"}
          onClose={close}
        >
          <form
            className="grid gap-3"
            onSubmit={async (event) => {
              event.preventDefault();
              setBusy(true);
              try {
                const body: Record<string, unknown> = {
                  display_name: form.display_name,
                  username: form.username,
                  role: form.role,
                  timezone: form.timezone,
                };
                if (form.password) body.password = form.password;
                if (editing.id) body.disabled = form.disabled;
                const saved = await api<User>(
                  editing.id ? "/users/" + editing.id : "/users",
                  {
                    method: editing.id ? "PATCH" : "POST",
                    body: JSON.stringify(body),
                  },
                );
                if (saved.id === selfId) onSelf(saved);
                close();
                await load();
              } catch (error) {
                onError(error);
              } finally {
                setBusy(false);
              }
            }}
          >
            <label>
              Display name
              <input
                value={form.display_name}
                required
                maxLength={80}
                onChange={(event) =>
                  setForm({ ...form, display_name: event.target.value })
                }
              />
            </label>
            <label>
              Username
              <input
                value={form.username}
                required
                autoComplete="off"
                maxLength={64}
                onChange={(event) =>
                  setForm({ ...form, username: event.target.value })
                }
              />
            </label>
            <label>
              {editing.id ? "New password" : "Password"}
              <input
                type="password"
                value={form.password}
                required={!editing.id}
                autoComplete="new-password"
                minLength={editing.id && !form.password ? undefined : 14}
                onChange={(event) =>
                  setForm({ ...form, password: event.target.value })
                }
              />
            </label>
            <label>
              Role
              <select
                value={form.role}
                onChange={(event) => setForm({ ...form, role: event.target.value })}
              >
                <option value="reader">Reader</option>
                <option value="admin">Administrator</option>
              </select>
            </label>
            <label>
              Timezone
              <TimezoneSelect
                aria-label="Profile timezone"
                value={form.timezone}
                onChange={(timezone) => setForm({ ...form, timezone })}
              />
            </label>
            {editing.id && (
              <label className={cn("check")}>
                <input
                  type="checkbox"
                  checked={form.disabled}
                  onChange={(event) =>
                    setForm({ ...form, disabled: event.target.checked })
                  }
                />
                Disabled
              </label>
            )}
            <p className={cn("footnote")}>
              This profile belongs only to {form.username || "this person"}.
              Passwords need at least 14 characters.
            </p>
            <button className={cn("button")} disabled={busy}>
              {editing.id ? "Save person" : "Add person"}
            </button>
          </form>
        </Dialog>
      )}
      {removing && (
        <Dialog title="Remove person" onClose={() => setRemoving(null)}>
          <p>
            Remove <Bidi text={removing.profile?.display_name || removing.username} />?
            Their saved reading state and private profile are deleted. Collected
            reports stay.
          </p>
          <div className={cn("row-actions")}>
            <button
              className={cn("button secondary")}
              onClick={() => setRemoving(null)}
            >
              Cancel
            </button>
            <button
              className={cn("button")}
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await api("/users/" + removing.id, { method: "DELETE" });
                  setRemoving(null);
                  await load();
                } catch (error) {
                  onError(error);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Remove
            </button>
          </div>
        </Dialog>
      )}
    </section>
  );
}
