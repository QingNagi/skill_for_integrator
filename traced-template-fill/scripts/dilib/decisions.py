"""任务内部的人工决策记录。记录 CLI 收到的原话，不推断填写者的身份。"""
import datetime
import json
import os
import re
import unicodedata
from pathlib import Path

from .common import DIError, ReviewBlocked, read_json, write_json
from .evidence import digest
from .preferences import locked_preferences, project_dir
from . import fs

GENESIS = "0" * 64
SOURCES = {"agent_relay": "Agent 转述", "confirm_cli": "终端交互", "word_reply": "Word 署名回复"}
BROKEN = "决定记录缺失或损坏，请从任务备份恢复原始 decisions.jsonl 及对应的 decisions.head.json 后重新定稿。"
HEAD_LABEL = "- 决定日志链头 SHA-256："
_OLD_HEAD_LABEL = "- 决定日志 SHA-256："


def excluded_sources(answers):
    """Aliases whose batch check was answered 'leave blank'; True when a specification check was."""
    aliases = set()
    for key, rec in answers.items():
        effect = rec.get("effect") if isinstance(rec, dict) else None
        if not isinstance(effect, dict) or rec.get("default"):
            continue
        if key.startswith("src:spec:") and effect.get("applicable") is False:
            return True
        if key.startswith("src:verify:") and effect.get("ok") is False:
            aliases.add(key.split(":", 2)[2])
    return aliases


def inactive_decision(key, answers):
    """Only retire questions scoped to an explicitly excluded measurement source."""
    parts = key.split(":")
    if parts[0] != "td" or len(parts) < 4:
        return False
    # The suffix is alias:sheet or alias:region for shared questions, and
    # alias:region:sheet for per-region questions with variable-length prefixes.
    if parts[1] in {"cond", "multi", "no_suffix", "sheet"}:
        alias = parts[-2]
    elif parts[1] == "duplicate":
        if len(parts) != 6:  # A template's duplicate ID has no source scope.
            return False
        alias = parts[-4]
    else:
        alias = parts[-3]
    if not re.fullmatch(r"S[0-9]+", alias):
        return False
    excluded = excluded_sources(answers)
    return excluded is True or alias in excluded


def protected_question(key):
    return key.startswith(("src:verify:", "src:spec:", "src:ocr:", "src:unread:")) or key.split(":")[:2] == ["td", "samplemap"]


def copied_request(task, quote):
    """Recognize both a continuous quotation and clauses copied from different parts of the task."""
    original = "".join((task or "").casefold().split())
    clauses = ["".join(part.casefold().split()).strip(".") for part in re.split(r"[。！？!?；;，,\n]+", quote or "")]
    clauses = [s for s in clauses if s]
    return bool(clauses) and all(clause in original for clause in clauses)


# A sentence copied from the request may settle a question only when it states this very decision.
SEGMENT_TOPIC = r"段序|分段|段的?归属|程序清单|测试程序"
OMISSION = r"留空|不填|省略|跳过|空着|不予填写"
UNIT_TOPIC = r"单位"
UNIT_FINDING = r"为准|一致|已核对|已核实|核对过|换算后?填写?|按.{0,8}单位"
CONDITION_TOPIC = r"工况|测试条件|试验条件"
CONDITION_FINDING = r"一致|为准|已核对|已核实|核对过|均在|下测得|实际"
SUFFIX_TOPIC = r"未注明(?:条件|工况)|未标注(?:条件|工况)|无(?:条件)?后缀"
SUFFIX_FINDING = r"适用|属于|纳入|按.{0,8}(?:工况|条件)"
DOUBT = r"不符|不一致|冲突|不同|未核|待核|是否|不能|无法|没有|[?？]"


def addressed_in_request(quote, *, omit_segments=False, units=False, conditions=False, no_suffix=False):
    """True when the copied request states each requested decision itself, not only a general instruction."""
    sentences = [s for s in re.split(r"[。！？!?；;\n]+", unicodedata.normalize("NFKC", quote or "")) if s.strip()]
    def stated(topic, finding):
        return any(re.search(topic, clause) and re.search(finding, clause) and not re.search(DOUBT, clause)
                   for sentence in sentences for clause in re.split(r"[,，]", sentence))
    wanted = []
    if omit_segments:
        wanted.append(any(re.search(SEGMENT_TOPIC, s) and re.search(OMISSION, s) for s in sentences))
    if units:
        wanted.append(stated(UNIT_TOPIC, UNIT_FINDING))
    if conditions:
        wanted.append(stated(CONDITION_TOPIC, CONDITION_FINDING))
    if no_suffix:
        wanted.append(stated(SUFFIX_TOPIC, SUFFIX_FINDING))
    return bool(wanted) and all(wanted)


def reply_hint(key, effect, *, requires_program=False, qid="", choice=None):
    """Tell the agent what the reviewer still has to say for this particular choice."""
    effect = effect if isinstance(effect, dict) else {}
    if key.startswith("src:spec:"):
        need = "审核人确认所供规范适用于本任务，例如“已核对，规范适用于本任务”"
    elif key.startswith("src:verify:"):
        need = "审核人确认测试数据属于本批，例如“已核对原始记录，数据属于本批”"
    elif key.startswith(VALUE_QUESTIONS):
        need = value_hint(effect) + "；无法说明时选“留空”"
    elif requires_program and "map" in effect and effect["map"] is None:
        need = "审核人说明缺少测试程序清单（段序依据）时如何处理，例如“缺少段序的实测值留空”；有清单时用 --evidence 附上"
    elif effect.get("units"):
        need = "审核人确认实测单位，例如“已核对单位，实测单位为 mV”"
    elif effect.get("conditions"):
        need = "审核人确认实际测试工况，例如“已核对，实际工况为中间电压”"
    elif effect.get("no_suffix") == "keep":
        need = "审核人确认未注明条件的测试项也属于所选工况"
    else:
        need = "审核人对本题的明确答复"
    pick = "“%s 选 %d”" % (qid, choice) if qid and choice else "题号和选项"
    return "需要%s，或由审核人直接回复%s；委托中的一般要求不能代替本题的核对结果" % (need, pick)


def numbered_reply(words, refs, choice, multiple=False):
    selected = re.findall(r"(?<![a-z0-9])([qb]\d+)\s*[=:选]\s*([0-9]+)(?![0-9])", words)
    if selected:
        values = {v for ref, v in selected if ref.upper() in refs}
        if values:
            return (choice is not None and values == {str(choice)}
                    and not re.search(r"是否|暂不|不要|如果|比如|例如|示例|[?？]|\b(?:whether|if|not|example)\b", words))
    ordinal = re.fullmatch(r"((?:两项|两题|以上|全部)?(?:均|都)|both\s+|all\s+)?(?:我?选(?:择)?\s*|option\s*|choice\s*)?第?([1-9一二三四五六七八九])(?:项|个选项|个)?", words.strip("。.! "))
    if ordinal:
        s = ordinal[2]
        return (not multiple or bool(ordinal[1])) and choice == (int(s) if s.isdecimal() else "一二三四五六七八九".index(s) + 1)
    return None


def source_confirmation(key, quote, refs=(), choice=None, multiple=False, *, explicit=False):
    """Check what the quoted reply affirms for this question. Provenance remains agent_relay."""
    words = unicodedata.normalize("NFKC", quote or "").casefold().strip()
    short = words.strip(" \t\r\n.。!！,，")
    if not explicit:
        numbered = numbered_reply(words, refs, choice, multiple)
        if numbered is not None:
            return numbered
        if re.fullmatch(r"(?:yes[, ]+)?(?:both|all)(?: (?:are )?(?:confirmed|correct|verified|applicable))?", short):
            return True
        if re.fullmatch(r"(?:(?:我|两项|两题|两份|两者|这两项|以上|全部)(?:都|均)?|都)?(?:是的?|对的?|没错|没问题|可以|同意|"
                        r"确认|已(?:核对|核实|确认|复核)(?:过|了)?|(?:再次|第[二三]次)核实)|"
                        r"(?:yes|yeah|yep|correct|ok(?:ay)?|confirmed|verified|agreed|i (?:agree|confirm))(?:,? (?:both|please proceed))?", short):
            return not multiple or bool(re.search(r"都|均|两项|两题|两份|两者|全部|以上|\b(?:both|all)\b", short))

    spec = key.startswith("src:spec:")
    subject = (r"规范|规格|标准|细则|\bspec(?:ification)?s?\b|\bstandard\b" if spec else
               r"本批|这批|该批|同批|批号|批次|样品|原始记录|实测记录|记录(?:都|均)?已|来源|数据表|读数表|\.xlsx?\b|"
               r"\b(?:batch|lot|samples?|spreadsheet|workbook|source (?:records?|data)|measurements?)\b")
    reviewed = r"(?:已经?|确已|经|本人|我|均已|都已)(?:逐份|逐项|认真|再次)?(?:核对|核实|确认|核查|复核|核验)|核(?:实|对)?过|核对(?:了|无误)|已核|\b(?:checked|verified|confirmed|validated)\b"
    finding = (r"(?:适用|适合|可以使用|可用于)|\b(?:appl(?:y|ies|icable)|suitable|valid for)\b" if spec else
               r"(?:属于|系|确为|确属|就是|是|来自|取自|对应|匹配|一致).{0,12}(?:本批|这批|该批|同批|同一批|同一组)|"
               r"(?:本批|这批|该批|同批)(?:的)?(?:原始|实测|采集|测试|数据|记录|样品)|(?:确认|核实)(?:为)?本批|"
               r"\b(?:belong(?:s)? to|(?:is|are|comes?|came) from|(?:is|are) (?:for|part of)|matches?|same (?:batch|lot))\b")
    # Naming the test program list says where the segment order comes from; it is no finding about the batch.
    listed = re.compile(r"(?:本批|这批|该批)?(?:测试程序清单|测试程序|测试清单|程序清单)(?:\.(?:csv|xlsx?))?")
    uncertain = (r"是否|能否|(?:(?:不|未|尚未|无法|不能|还没|没有|待)(?:能|曾|经|敢|予以)?(?:确定|确认|核实|核对|适用|属于|是|对应|匹配))|"
                 r"不属|不同批|[?？]|\b(?:not|never|unverified|unknown|uncertain|whether|isn't|aren't|doesn't|cannot)\b")
    instruction = r"^(?:(?:请|麻烦|需要|务必|先|要|待|将|把|根据|按照)|(?:please|check|verify|confirm whether|use|copy|fill|populate)\b)"
    clauses = re.split(r"[。;；,，\n]|\.\s+|(?:但是|不过|然而|\bbut\b)|(?:并|再|进一步)(?=将|把)", words)
    direct_finding = r"(?:本任务|本次|本批)?适用|applicable|it applies"
    affirmed = spec and any(re.fullmatch(direct_finding, c.strip()) for c in clauses)
    for clause in (s.strip() for s in clauses):
        clause = listed.sub("", clause)
        if not clause or re.search(instruction, clause) or not re.search(subject, clause):
            continue
        if re.search(uncertain, clause):
            return False
        if re.search(reviewed, clause) or re.search(finding, clause.replace("适用范围", "")):
            affirmed = True
    if affirmed:
        return True
    if explicit:
        return False
    # Common direct replies omit the subject supplied by the displayed question.
    if spec:
        return bool(re.fullmatch(r"(?:(?:本任务|本次|本批|可以)?适用|适用于(?:本任务|本次|本批)|applicable|it applies)", short))
    return bool(re.fullmatch(r"(?:同一批(?:次)?|本批(?:适用|无误)|属于本批|(?:我|本人)?核过这份[：:].{1,15}对应|same (?:batch|lot))", short))


VALUE_QUESTIONS = ("td:interpret:", "td:interpret_if:", "td:val:")
DOUBTFUL = r"是否|未核|待核|不能确认|不确定|不要|并非|不是|[?？]|\b(?:not|unknown|whether)\b"


def value_names(key, question=None):
    """Identifiers by which a reply can name the parameter of a value question: its symbol and the
    sheet labels that hold its readings, with and without the condition suffix."""
    parts = key.split(":")
    symbol = ""
    if len(parts) > 3 and parts[1] == "interpret_if":
        symbol = parts[3]
    elif len(parts) > 2 and parts[1] in ("interpret", "val"):
        symbol = parts[2]
    names = {symbol} if symbol else set()
    for label in (question or {}).get("source_labels") or []:
        names.update((label, label.rsplit("_", 1)[0] if "_" in label else label))
    return tuple(sorted(names - {""}))


DASHES = str.maketrans({"−": "-", "–": "-", "—": "-", "﹣": "-", "－": "-"})


def _names(sentence, name):
    name = "".join(name.casefold().split()).translate(DASHES)
    if re.fullmatch(r"[a-z][a-z0-9]*[+-]?", name):
        # VOD is not named by △VOD or DOTVOD, but it is by the label VOD_VOS_… or the reading VOD_Vnorm.
        return bool(re.search(r"(?<![a-z0-9_+△δ])" + re.escape(name) + r"(?![a-z0-9+\-])", sentence))
    return name in sentence


def _part_terms(part):
    terms = set()
    for digit, result in re.findall(r"(?<!\d)([01])\s*(?:均|都)?(?:表示|代表|为|是|即|对应|填|=|means?|is|indicates?)\s*[“\"']?"
                                    r"(通过|合格|成功|失败|不通过|不合格|pass(?:ed)?|fail(?:ed)?)", part):
        passed = result in ("通过", "合格", "成功", "pass", "passed")
        terms.add("pass%d" % (int(digit) if passed else 1 - int(digit)))
    if re.search(r"实测(?:读数|数值|值)|原始(?:测量|实测|读数|数值)|测量(?:数值|值)|原样(?:填|记录)|"
                 r"\b(?:raw|measured|measurement) (?:values?|readings?|numbers?|measurements?)\b", part):
        terms.add("measurement")
    if re.search(r"相反极性|按负值|取负|取反|反转极性|绝对值|\b(?:negat(?:e|ed)|invert|absolute value)\b", part):
        terms.add("negate")
    if re.search(r"带符号|保留.{0,5}(?:符号|正负)|原(?:始)?符号|\bsigned\b", part):
        terms.add("signed")
    if re.search(r"(?:填|记|写|做|算)(?:写)?判定|与限值比较|按限值|\b(?:judg(?:e)?ment|compare.{1,12}limits?)\b", part):
        terms.add("limits")
    return terms


def value_terms(text, names=(), others=()):
    """Conventions the text states for the parameters in ``names``.

    A sentence counts for a parameter when it names it. A sentence that names no parameter at all
    ("1 表示通过") states a convention that holds for every one. A sentence about some other parameter
    of ``others`` says nothing about this one, so the absolute values of VTL never settle VTH+.
    """
    sentences = re.split(r"[。;；\n]|\.\s+", unicodedata.normalize("NFKC", text or "").casefold().translate(DASHES))
    confirmed = set()
    for sentence in sentences:
        scope = ()
        for part in re.split(r"[,，]", sentence):
            named = {n for n in (*others, *names) if _names(part, n)}
            if named:
                scope = named
            if not re.search(DOUBTFUL, part) and (not names or not scope or any(n in scope for n in names)):
                confirmed |= _part_terms(part)
    return confirmed


def value_hint(effect):
    """The statement a reviewer has to give for this kind of value question."""
    mode = effect.get("kind") or effect.get("mode")
    if mode == "flags":
        return "审核人说明标志的含义，例如“%s 表示通过”" % effect.get("pass_code", 1)
    if mode == "limits":
        if effect.get("sign") == "negate":
            return "审核人说明数据的极性，例如“数据记录的是绝对值，按负值比较后填判定”"
        return "审核人说明该值的填法，例如“与限值比较后填判定”；数据记录的是绝对值时请一并说明"
    if mode == "negate":
        return "审核人说明数据的极性，例如“数据记录的是绝对值，按负值填写”"
    if mode in ("raw", "measurement"):
        return "审核人说明该值的填法，例如“按原始实测值填写”"
    return "审核人说明该值的含义或填法"


def value_confirmation(effect, quote, refs, choice, names=(), others=()):
    mode = effect.get("kind") or effect.get("mode")
    if mode == "blank":
        return True
    words = unicodedata.normalize("NFKC", quote or "").strip().casefold()
    numbered = numbered_reply(words, refs, choice)
    if numbered is not None:
        return numbered
    if effect.get("free"):
        required = value_terms(effect.get("text"))
    elif mode == "flags":
        required = {"pass%s" % effect.get("pass_code")}
    elif mode == "limits":
        # "填判定" compares the readings as recorded. Taking them for absolute values is the exception
        # and has to be said for this very parameter.
        required = {"limits"} | ({"negate"} if effect.get("sign") == "negate" else set())
    elif mode in ("raw", "measurement"):
        required = {"measurement"}
    elif mode == "negate":
        required = {"negate"}
    else:
        return False
    confirmed = value_terms(words, names, others)
    for code in ("pass0", "pass1"):
        if code in required and ({'pass0', 'pass1'} - {code}) & confirmed:
            return False
    stated = {"negate", "signed"} & confirmed
    if effect.get("sign", "signed") == "negate":
        if "signed" in stated:
            return False
    elif mode in ("limits", "raw", "measurement") and "negate" in stated:
        return False
    return bool(required) and required <= confirmed


def value_option(options, text):
    hold = text.strip("。.! ").casefold() in ("留空", "暂留空", "先留空", "跳过", "不填", "leave blank", "skip")
    matches = []
    for i, opt in enumerate(options):
        effect = opt["effect"]
        blank = (effect.get("mode") or effect.get("kind")) == "blank"
        if hold == blank and value_confirmation(effect, text, (), None):
            matches.append(i)
    return matches[0] if len(matches) == 1 else None


def stored_reply_needed(key, rec, task, question_id):
    if not isinstance(rec, dict) or not key.startswith((*VALUE_QUESTIONS, "src:spec:", "src:verify:")):
        return False
    if rec.get("source") in ("confirm_cli", "word_reply") or rec.get("word_draft") or rec.get("evidence"):
        return False
    if key.startswith(VALUE_QUESTIONS) and isinstance(rec.get("effect"), dict) and rec["effect"].get("free"):
        return True
    indices = rec.get("choice") or []
    choice = indices[0] + 1 if len(indices) == 1 and isinstance(indices[0], int) else None
    return needs_reviewer_reply(key, rec.get("effect"), task, rec.get("user_quote"),
                                refs=(question_id, rec.get("quoted_id")), choice=choice,
                                names=tuple(rec.get("names") or ()), others=tuple(rec.get("others") or ()))


def needs_reviewer_reply(key, effect, task, quote, *, requires_program=False, refs=(), choice=None, multiple=False,
                         names=None, others=()):
    """A request to fill a form does not attest to the identities or conventions subsequently queried.

    ``names`` are the identifiers of the parameter a value question is about and ``others`` those of
    every other one, so a reply about one parameter settles that parameter only."""
    if not isinstance(effect, dict):
        return False
    if ((key.startswith("src:spec:") and effect.get("applicable") is True)
            or (key.startswith("src:verify:") and effect.get("ok") is True)):
        return not source_confirmation(key, quote, refs, choice, multiple)
    if key.startswith(VALUE_QUESTIONS):
        return not value_confirmation(effect, quote, refs, choice, value_names(key) if names is None else names, others)
    context = bool(effect.get("units") or effect.get("conditions") or effect.get("no_suffix") == "keep")
    omit_segments = requires_program and "map" in effect and effect["map"] is None
    if not (context or omit_segments or (protected_question(key) and (effect.get("ok") or effect.get("applicable")))):
        return False
    if not quote:
        return context or omit_segments
    plain = "".join(quote.split()).strip("。；;，,.")
    if not plain or not copied_request(task, quote):
        return False
    # Accept a pre-existing explicit review statement. A generic instruction is already in the job.
    if omit_segments:
        explicit = ("没有清单时留空", "缺少清单时留空", "未测项留空", "省略这些段")
        if addressed_in_request(quote, omit_segments=True):
            return False
    elif context:
        explicit = ("已核对单位", "实测单位为", "原始单位为", "实际工况为", "实际测试条件", "均在", "下测得")
        if addressed_in_request(quote, units=bool(effect.get("units")), conditions=bool(effect.get("conditions")),
                                no_suffix=effect.get("no_suffix") == "keep"):
            return False
    else:
        explicit = ("已复核", "已核对", "已核实")
    return not any(word in plain for word in explicit)


def require_quote(quote, action):
    if not quote or not quote.strip():
        raise DIError('%s 需要 --user-quote "用户原话"；请先让用户本人确认。' % action)
    if "--defaults" in action:
        words = quote.casefold().strip()
        affirmative = re.search(r"(?:按|采用|使用|接受|同意|允许|选用|用)(?:全部|所有|本次|这些|其余|剩余的?|的|系统|程序|建议的?)*(?:默认|推荐)"
                                r"|\b(?:use|apply|accept|approve)\s+(?:(?:the|all|remaining)\s+)*(?:defaults?|recommended)\b", words)
        qualified = re.search(r"(?:不(?:要|能|可|许)?|拒绝|禁止|别|是否|不能确定|请先询问)[^。；;\n]{0,12}(?:默认|推荐)"
                              r"|\b(?:not|never|do not|don't|whether|ask if)\b[^.;\n]{0,28}\b(?:defaults?|recommended)\b", words)
        if not affirmative or qualified:
            raise DIError("按推荐项出稿须引用用户明确同意采用默认或推荐选项的原话；普通的出稿要求不足以确认待答问题。")


def answer_binding(answer):
    return digest([answer["effect"], answer.get("evidence"), answer.get("rule_sha256")])


def _chain(data):
    head = GENESIS
    chained = False
    events = []
    for line in data.splitlines():
        event = json.loads(line)
        if not (isinstance(event, dict) and isinstance(event.get("action"), str)
                and isinstance(event.get("user_quote"), str) and event["user_quote"].strip()):
            raise ReviewBlocked(BROKEN)
        if "hash" in event:
            expected = digest({k: v for k, v in event.items() if k != "hash"})
            if event.get("prev_hash") != head or event["hash"] != expected or event.get("source") not in SOURCES:
                raise ReviewBlocked(BROKEN)
            head = expected
            chained = True
        elif chained or "source" in event or "prev_hash" in event:
            raise ReviewBlocked(BROKEN)
        else:
            # Preserve the original bytes of legacy receipts. The first new
            # event commits to their ordered contents as a single prefix.
            head = digest([head, event])
        events.append(event)
    return events, head


def _append_bytes(path, data):
    with fs.open(path, "ab") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _event_line(event, prefix):
    separator = b"\n" if prefix and not prefix.endswith(b"\n") else b""
    return separator + json.dumps(event, ensure_ascii=False).encode("utf-8") + b"\n"


def _load(path, optional=False):
    """Caller holds the ledger lock. Finish interrupted appends before reading."""
    checkpoint = path.with_suffix(".head.json")
    try:
        state = read_json(checkpoint)
        if state is None and fs.exists(checkpoint):
            raise ReviewBlocked(BROKEN)
        if not fs.exists(path) and not optional and state is None:
            raise ReviewBlocked(BROKEN)
        data = fs.read_bytes(path) if fs.exists(path) else b""
        pending = state.get("pending") if state is not None else None
        prefix = data[:state["offset"]] if pending is not None else data
        events, head = _chain(prefix)
        if state is None:
            if events and "hash" in events[-1]:
                raise ReviewBlocked(BROKEN)
        elif state["hash"] != head:
            raise ReviewBlocked(BROKEN)
        if pending is not None:
            line = _event_line(pending, prefix)
            suffix = data[len(prefix):]
            if len(prefix) != state["offset"] or not line.startswith(suffix):
                raise ReviewBlocked(BROKEN)
            events, head = _chain(prefix + line)
            _append_bytes(path, line[len(suffix):])
            write_json(checkpoint, {"hash": head})
            data = prefix + line
        return events, head, data
    except (AttributeError, ValueError, KeyError, TypeError, UnicodeError) as exc:
        raise ReviewBlocked(BROKEN) from exc


def ledger(path, optional=False):
    if not fs.is_dir(path.parent):
        raise ReviewBlocked(BROKEN)
    with locked_preferences(path.parent, "decisions.lock"):
        events, head, _ = _load(path, optional)
        return events, head


def record_decision(job, action, quote, *, source="agent_relay", **details):
    require_quote(quote, action)
    path = Path(job.p("decisions.jsonl"))
    checkpoint = path.with_suffix(".head.json")
    with locked_preferences(path.parent, "decisions.lock"):
        _, head, data = _load(path, optional=True)
        event = {"time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                 "action": action, "source": source, "user_quote": quote, "prev_hash": head, **details}
        event["hash"] = digest(event)
        write_json(checkpoint, {"hash": head, "offset": len(data), "pending": event})
        _append_bytes(path, _event_line(event, data))
        write_json(checkpoint, {"hash": event["hash"]})
        report = Path(job.p("审核报告.md"))
        if fs.exists(report):
            lines = fs.read_text(report, "utf-8").split("\n")
            for i, line in enumerate(lines):
                if line.startswith((HEAD_LABEL, _OLD_HEAD_LABEL)):
                    lines[i] = HEAD_LABEL + event["hash"]
                    break
            else:
                lines.insert(2, HEAD_LABEL + event["hash"])
            with fs.named_temporary_file(mode="w", dir=report.parent, encoding="utf-8", delete=False) as tmp:
                tmp.write("\n".join(lines))
            try:
                fs.replace(tmp.name, report)
            finally:
                fs.unlink(Path(tmp.name), missing_ok=True)


def _receipt(events, key, answer):
    for event in reversed(events):
        if event["user_quote"] != answer.get("user_quote"):
            continue
        if answer.get("word_draft"):
            fields = {"key": key, "option": answer["label"], "fp": answer["fp"],
                      "draft": answer["word_draft"], "author": answer.get("confirmed_by"),
                      "comment": answer.get("word_parent"), "reply": answer.get("word_reply")}
            if (event["action"] == "Word 核对" and event.get("source", "word_reply") == "word_reply"
                    and all(event.get(k) == v for k, v in fields.items())):
                if _binding_matches(event, answer):
                    return event
        else:
            interactive = answer.get("source") == "confirm_cli"
            action = "confirm" if interactive else ("answer --remember" if answer.get("remember") else "answer")
            if event["action"] != action or event.get("source", "agent_relay") != ("confirm_cli" if interactive else "agent_relay"):
                continue
            choices = event.get("answers")
            if isinstance(choices, list) and any(isinstance(c, dict) and c.get("key") == key
                    and c.get("answer") == answer.get("label") and c.get("fp") == answer.get("fp")
                    and _binding_matches(c, answer) for c in choices):
                return event


def _binding_matches(entry, answer):
    if "binding" in entry or answer.get("receipt_version"):
        return entry.get("binding") == answer_binding(answer)
    return True  # 1.1 receipts bound the original quote, question, option and input fingerprint.


def verify_receipts(job, draft, input_fp, require_signed=False):
    local = Path(job.p("decisions.jsonl"))
    answers_now = job.read("answers.json", {})
    current = {key: answer for key, answer in answers_now.items() if isinstance(answer, dict)
               and (not input_fp or answer.get("fp") == input_fp)}
    required = [(local, key, key, answer) for key, answer in current.items()
                if (protected_question(key) or answer.get("remember")) and not answer.get("default")]
    facts = job.read("facts.json", {})
    for fact in facts.get("facts", []):
        scope = fact["scope"]
        if not isinstance(scope, dict) or not scope.get("shared"):
            continue
        shared = read_json(project_dir(job) / "facts" / (scope["shared"] + ".json"), {})
        if not shared.get("origin_job") or not shared.get("answer"):
            raise ReviewBlocked("复用的决定记录缺失，请在本任务重新确认。")
        origin = Path(shared["origin_job"]) / "decisions.jsonl"
        if not fs.is_file(origin):
            raise ReviewBlocked("复用决定的原任务记录缺失或已移动。请恢复原任务路径，或在本任务重新确认并生成草稿。")
        required.append((origin, shared.get("question", scope["question"]), scope["question"], shared["answer"]))
        current.setdefault(scope["question"], shared["answer"])
    exception = job.data.get("draft_exceptions", {}).get(draft)
    legacy_defaults = not exception and any(item.get("kind") == "default"
        for item in job.data.get("unverified", {}).get(draft, []))
    paths = {item[0] for item in required}
    if exception or legacy_defaults:
        paths.add(local)
    ledgers = {path: ledger(path)[0] for path in paths}
    if local not in paths:
        ledger(local, optional=True)
    audit = []
    for path, origin_key, key, answer in required:
        event = _receipt(ledgers[path], origin_key, answer)
        if not event:
            raise ReviewBlocked("决定记录与 %s 的用户原话、选项或输入版本不符，请核对后重新确认。" % key)
        if protected_question(key):
            source = event.get("source", "word_reply" if event["action"] == "Word 核对" else "agent_relay")
            audit.append({"key": key, "label": answer["label"], "source": source, "fp": answer["fp"],
                          "time": event.get("time", "旧记录未登记时间"), "author": event.get("author") or "未登记姓名",
                          **({"inactive": True} if inactive_decision(key, current) else {})})
    if exception and not any(e["action"] == exception["action"] and e.get("draft") == draft and
                             digest(e["user_quote"]) == exception["quote_sha256"] for e in ledgers[local]):
        raise ReviewBlocked("草稿例外操作缺少对应的决定记录，请恢复原始记录或重新生成草稿。")
    if legacy_defaults and not any(e["action"] in ("draft --defaults", "draft --defaults --discard-edits")
                                   and e.get("draft") == draft for e in ledgers[local]):
        raise ReviewBlocked("旧草稿的默认选项缺少原始决定记录，请重新生成草稿并核对。")
    confirmed = {row["key"] for row in audit}
    for item in job.data.get("unverified", {}).get(draft, []):
        key = item.get("key", "")
        if protected_question(key) and key not in confirmed:
            audit.append({"key": key, "label": item.get("detail", ""), "source": "未确认",
                          "fp": input_fp or "", "time": "—", "author": "—"})
            confirmed.add(key)
    # A decision about an excluded source keeps its receipt check but needs no signature: it fills nothing.
    unsigned = [row["key"] for row in audit if row["source"] not in ("word_reply", "confirm_cli") and not row.get("inactive")]
    if unsigned and require_signed:
        raise ReviewBlocked("以下决定需要署名确认：" + "、".join(unsigned)
                            + "。请在草稿的 Word 核对批注下回复“确认 N”，或由本人在交互终端运行 confirm。")
    return audit


def signed_preference(job):
    try:
        value = read_json(project_dir(job) / "preferences.json", {}).get("require_signed", False)
    except (ValueError, AttributeError) as exc:
        raise DIError("请检查项目偏好 preferences.json 的 JSON 格式。") from exc
    if not isinstance(value, bool):
        raise DIError("项目偏好 require_signed 须为 true 或 false。")
    return value
