"""Train his own mind: a LoRA on Gemma 4 12B with Unsloth, 4-bit, then a GGUF for Ollama.

    python3 train_mind.py train.jsonl OUT_DIR

train.jsonl: one {"messages": [...]} conversation per line (tars_mind.export).
Fits a 12 GB card: 4-bit base, short examples (1024 tokens), one at a time.
"""
import json
import os
import sys
import urllib.request

MAX_LEN = 1024


def base_model():
    """Unsloth's copy of Gemma 4 12B (instruction-tuned), found on Hugging Face rather than
    guessed. MIND_BASE overrides it."""
    if os.environ.get("MIND_BASE"):
        return os.environ["MIND_BASE"]
    url = "https://huggingface.co/api/models?author=unsloth&search=gemma-4-12b&limit=50"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            names = [m["id"] for m in json.load(r)]
    except Exception as e:  # noqa: BLE001
        print(f"(couldn't search Hugging Face: {e}; trying the usual name)")
        names = []
    plain = [n for n in names if "it" in n.lower().split("/")[-1].split("-")
             and "gguf" not in n.lower() and "unified" not in n.lower()]
    for pick in (lambda n: n.lower().endswith("gemma-4-12b-it"),
                 lambda n: "bnb-4bit" in n.lower(), lambda n: True):
        got = [n for n in plain if pick(n)]
        if got:
            return got[0]
    return "unsloth/gemma-4-12b-it"


def main(train_file, out):
    from unsloth import FastModel
    from unsloth.chat_templates import get_chat_template, train_on_responses_only
    from datasets import Dataset
    from trl import SFTConfig, SFTTrainer

    name = base_model()
    print(f"== Base: {name} (downloads once, about 8 GB) ==", flush=True)
    model, tokenizer = FastModel.from_pretrained(model_name=name, max_seq_length=MAX_LEN,
                                                 load_in_4bit=True, full_finetuning=False)
    model = FastModel.get_peft_model(model, finetune_vision_layers=False, finetune_language_layers=True,
                                     finetune_attention_modules=True, finetune_mlp_modules=True,
                                     r=16, lora_alpha=16, lora_dropout=0, bias="none", random_state=3407)
    tokenizer = get_chat_template(tokenizer, chat_template="gemma-4")
    rows = [json.loads(line) for line in open(train_file, encoding="utf-8") if line.strip()]

    def text(conv):
        t = tokenizer.apply_chat_template(conv["messages"], tokenize=False, add_generation_prompt=False)
        return t.removeprefix("<bos>")
    data = Dataset.from_list([{"text": text(r)} for r in rows])
    print(f"== Training on {len(data)} conversations ==", flush=True)
    trainer = SFTTrainer(
        model=model, tokenizer=tokenizer, train_dataset=data,
        args=SFTConfig(dataset_text_field="text", max_length=MAX_LEN, per_device_train_batch_size=1,
                       gradient_accumulation_steps=4, warmup_steps=5, num_train_epochs=2,
                       learning_rate=1e-4, logging_steps=5, optim="adamw_8bit", weight_decay=0.001,
                       lr_scheduler_type="linear", seed=3407, report_to="none",
                       output_dir=os.path.join(out, "checkpoints")))
    trainer = train_on_responses_only(trainer, instruction_part="<|turn>user\n",
                                      response_part="<|turn>model\n")
    trainer.train()
    model.save_pretrained(os.path.join(out, "lora"))
    tokenizer.save_pretrained(os.path.join(out, "lora"))
    print("== Making the GGUF for Ollama (q4_k_m) ==", flush=True)
    model.save_pretrained_gguf(os.path.join(out, "gguf"), tokenizer, quantization_method="q4_k_m")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
