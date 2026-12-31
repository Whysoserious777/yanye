import { computed, nextTick, ref, type Ref } from "vue";
import { api, errorText } from "../app/data";
import type { Evidence } from "./reading";

export type Conversation = {
  id: string;
  title: string;
  archived: boolean;
  updated_at: string;
};
export type Turn = {
  number: number;
  question: string;
  selection?: { text: string; page_no: number | null };
  created_at: string;
  retrieval?: "hybrid" | "dense" | "sparse";
  answer: string;
  sufficient: boolean;
  mode: string;
  evidence: Evidence[];
};

export function usePaperChat(version: string, error: Ref<string>) {
  const url = "/versions/" + version + "/conversations";
  const chats = ref<Conversation[]>([]);
  const active = ref("");
  const turns = ref<Turn[]>([]);
  const thread = ref<HTMLElement>();
  const loading = ref(false);
  const archived = ref(false);
  const drawer = ref(false);
  const editing = ref(false);
  const title = ref("");
  const question = ref("");
  const drafts = new Map<string, string>();
  const selected = computed(() =>
    chats.value.find((c) => c.id === active.value),
  );
  const visible = computed(() =>
    chats.value.filter((c) => c.archived === archived.value),
  );
  let serial = 0;

  function bottom() {
    void nextTick(() => {
      if (thread.value) thread.value.scrollTop = thread.value.scrollHeight;
    });
  }
  function switchTo(id: string, rows: Turn[]) {
    drafts.set(active.value, question.value);
    active.value = id;
    turns.value = rows;
    question.value = drafts.get(id) || "";
    editing.value = false;
    drawer.value = false;
    bottom();
  }
  async function choose(id: string) {
    const at = ++serial;
    error.value = "";
    loading.value = true;
    try {
      const res = id
        ? (await api.get<Conversation & { turns: Turn[] }>(url + "/" + id)).data
        : null;
      if (at !== serial) return;
      archived.value = res?.archived || false;
      switchTo(id, res?.turns || []);
    } catch (e) {
      if (at === serial) error.value = errorText(e);
    } finally {
      if (at === serial) loading.value = false;
    }
  }
  async function load() {
    const at = ++serial;
    loading.value = true;
    try {
      const { data } = await api.get<Conversation[]>(url);
      if (at !== serial) return;
      chats.value = data;
      await choose(
        selected.value?.id || data.find((c) => !c.archived)?.id || "",
      );
    } catch (e) {
      if (at === serial) error.value = errorText(e);
    } finally {
      if (at === serial) loading.value = false;
    }
  }
  async function change(
    update: Partial<Pick<Conversation, "archived" | "title">>,
  ) {
    if (!selected.value || loading.value) return;
    const at = ++serial;
    loading.value = true;
    error.value = "";
    try {
      const { data } = await api.patch<Conversation>(
        url + "/" + active.value,
        update,
      );
      if (at !== serial) return;
      chats.value = chats.value.map((c) => (c.id === data.id ? data : c));
      editing.value = false;
      archived.value = data.archived;
    } catch (e) {
      if (at === serial) error.value = errorText(e);
    } finally {
      if (at === serial) loading.value = false;
    }
  }
  async function branch(number: number) {
    if (!selected.value || loading.value) return false;
    const at = ++serial;
    loading.value = true;
    error.value = "";
    try {
      const { data } = await api.post<Conversation & { turns: Turn[] }>(
        url + "/" + active.value + "/branches/" + number,
      );
      if (at !== serial) return false;
      const { turns: rows, ...chat } = data;
      chats.value.unshift(chat);
      archived.value = false;
      switchTo(chat.id, rows);
      return true;
    } catch (e) {
      if (at === serial) error.value = errorText(e);
      return false;
    } finally {
      if (at === serial) loading.value = false;
    }
  }
  async function removeChat() {
    const chat = selected.value;
    if (!chat || loading.value) return;
    if (
      !window.confirm(
        "确定永久删除会话「" +
          chat.title +
          "」及其中的 " +
          turns.value.length +
          " 轮问答吗？此操作无法撤销，其他会话、已有分支和论文原文都会保留。",
      )
    )
      return;
    const at = ++serial;
    loading.value = true;
    error.value = "";
    try {
      await api.delete(url + "/" + chat.id, {
        params: { expected_turns: turns.value.length },
      });
      if (at !== serial) return;
      chats.value = chats.value.filter((c) => c.id !== chat.id);
      switchTo("", []);
      drafts.delete(chat.id);
      archived.value = false;
    } catch (e) {
      if (at === serial) error.value = errorText(e);
    } finally {
      if (at === serial) loading.value = false;
    }
  }
  function received(
    answer: Turn & { conversation: Conversation },
    text: string,
    selection: Turn["selection"],
  ) {
    const { conversation, ...row } = answer;
    chats.value = [
      conversation,
      ...chats.value.filter((c) => c.id !== conversation.id),
    ];
    drafts.delete(active.value);
    question.value = "";
    archived.value = false;
    active.value = conversation.id;
    turns.value.push({ ...row, question: text, selection });
    bottom();
  }
  return {
    active,
    turns,
    thread,
    loading,
    archived,
    drawer,
    editing,
    title,
    question,
    selected,
    visible,
    bottom,
    choose,
    load,
    change,
    branch,
    removeChat,
    received,
  };
}
