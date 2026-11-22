import { useState } from "react";
import { api } from "../lib/api";
import type { ProjectState } from "../lib/types";
import { Button, Field, Modal, TextArea, TextInput } from "./ui";

const STARTERS = [
  {
    label: "海边悬疑",
    text: "一座常年被海雾包围的港城。替亡母整理旧邮局的女儿，发现一封写给自己的、日期在三个月后的信。",
  },
  {
    label: "旧城奇谈",
    text: "民国旧城里，一家只在雨夜开门的当铺，收的不是物件，而是人最想忘掉的一段记忆。",
  },
  {
    label: "远星科幻",
    text: "人类最后一艘世代飞船上，负责维护记忆库的工程师发现，船已经抵达目的地三百年了，只是所有人都被留在了出发那天。",
  },
  {
    label: "小城群像",
    text: "县城老电影院拆迁前最后一个月，五个彼此看不顺眼的人被迫一起办一场告别放映。",
  },
];

export function NewProjectDialog({
  open,
  onClose,
  onCreated,
  notify,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (session: ProjectState) => void;
  notify: (message: string, tone?: "info" | "error" | "success") => void;
}) {
  const [seed, setSeed] = useState("");
  const [title, setTitle] = useState("");
  const [language, setLanguage] = useState("zh-CN");
  const [busy, setBusy] = useState(false);

  async function create() {
    if (!seed.trim()) {
      notify("先写下一句故事构想。", "error");
      return;
    }
    setBusy(true);
    try {
      const session = await api.createSession(seed.trim(), title.trim(), language);
      onCreated(session);
      setSeed("");
      setTitle("");
      notify("项目已建立。先和策划编辑把需求聊清楚。", "success");
    } catch (error) {
      notify(error instanceof Error ? error.message : "创建项目失败。", "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      title="开一部新长篇"
      eyebrow="A NEW MANUSCRIPT"
      onClose={onClose}
      wide
      footer={
        <>
          <span className="modal-foot-note">先有一个念头就够了，细节可以边聊边定。</span>
          <Button variant="ghost" onClick={onClose}>
            取消
          </Button>
          <Button loading={busy} icon={<span className="brush-mark">起</span>} onClick={create}>
            建立书桌
          </Button>
        </>
      }
    >
      <div className="new-project">
        <div className="new-project__main">
          <Field label="最初的那个念头" hint="一句话、一个画面、一个疑问都可以">
            <TextArea
              value={seed}
              onChange={(event) => setSeed(event.target.value)}
              rows={7}
              autoFocus
              placeholder="例如：一座被海雾包围的港城，替亡母整理旧邮局的女儿，发现一封写给自己的未来来信……"
            />
          </Field>
          <div className="starter-row">
            {STARTERS.map((starter) => (
              <button
                key={starter.label}
                type="button"
                className="starter-chip"
                onClick={() => setSeed(starter.text)}
              >
                {starter.label}
              </button>
            ))}
          </div>
          <div className="form-grid form-grid--2">
            <Field label="暂定书名" hint="可以留空">
              <TextInput
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="未命名长篇"
                maxLength={120}
              />
            </Field>
            <Field label="写作语言">
              <select
                className="text-input"
                value={language}
                onChange={(event) => setLanguage(event.target.value)}
              >
                <option value="zh-CN">中文（简体）</option>
                <option value="en">English</option>
              </select>
            </Field>
          </div>
        </div>
        <aside className="new-project__aside">
          <div className="eyebrow">流程</div>
          <ol className="process-list">
            <li>
              <span>一</span>
              <div>
                <strong>聊清需求</strong>
                <p>世界、人物、篇幅、读者，由你确认。</p>
              </div>
            </li>
            <li>
              <span>二</span>
              <div>
                <strong>梗概与人物</strong>
                <p>先看故事站不站得住，再看谁在推它。</p>
              </div>
            </li>
            <li>
              <span>三</span>
              <div>
                <strong>五幕章纲</strong>
                <p>每一章的功能、转折与伏笔都写清楚。</p>
              </div>
            </li>
            <li>
              <span>四</span>
              <div>
                <strong>落笔与付梓</strong>
                <p>逐章写、逐章校，最后导出三种格式。</p>
              </div>
            </li>
          </ol>
          <p className="aside-note">
            所有阶段都可以停下来修改。没有你的确认，故事不会往下走。
          </p>
        </aside>
      </div>
    </Modal>
  );
}
