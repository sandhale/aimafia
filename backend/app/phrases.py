"""Phrase library, personality voices and text styling for the AI agents.

Kept separate from the decision logic in ``ai.py``: rules decide *what* an agent says, this
module decides *how it sounds* when no LLM is configured (and gives the LLM a voice guide when
one is).

Placeholders: ``{t}`` target player, ``{p}`` the person being answered, ``{me}`` the speaker.
"""
from __future__ import annotations

import random
import re

EMOJIS = ["🤔", "👀", "😅", "😬", "🕵️", "🔥", "😏", "🙃", "🧐"]
REACTIONS = ["👀", "😂", "🤔", "😬", "🔥", "🙌", "😅", "lol", "hmm...", "wow", "true", "fair", "yikes", "oof", "ha", "interesting"]
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")

# How each personality talks - used as the voice guide in LLM prompts.
VOICE = {
    "aggressive": "blunt, loud and confrontational; short punchy sentences, exclamation marks, calls people out directly",
    "analytical": "calm and precise; points at specific things people said or did, uses words like 'contradiction' and 'pattern'",
    "defensive": "easily rattled, quick to justify yourself and to ask for proof; a bit wounded when accused",
    "quiet": "very short, lowercase, understated; speaks rarely and only when it matters; trailing '...'",
    "persuasive": "warm, confident and inclusive; says 'let's' and 'think about it'; steers the group toward a decision",
    "reactive": "emotional and dramatic; ALL CAPS bursts, 'wait what', 'omg', strong immediate reactions",
    "strategic": "cool and planning-minded; talks about alliances, narrowing suspects and coordinating votes",
    "skeptical": "doubts everyone's motives; asks 'who benefits?' and 'why so convenient?'",
    "unpredictable": "playful and chaotic; jokes, hot takes, sudden changes of mind, the occasional 'plot twist'",
}

# "Who would you vote for?" asks for an opinion - it is not an accusation, even though it says "vote".
ASKING_RE = re.compile(r"\b(who (would|do|will) you|what do you|what'?s your|whats your|your read|your thoughts|any thoughts)\b", re.I)

# Neutral reactions for personalities that shouldn't be cracking up (everyone else uses REACTIONS).
REACTION_POOLS = {
    "analytical": ["hmm...", "interesting", "noted", "fair", "true", "hm"],
    "strategic": ["noted", "hmm...", "fair", "interesting", "true"],
    "quiet": ["hmm...", "👀", "...", "true", "mm"],
}

# --------------------------------------------------------------------------- generic pools
T: dict[str, list[str]] = {
    "accuse": [
        "I don't love how {t} has been acting. Something's off.",
        "{t} is my main suspect right now.",
        "Anyone else getting Mafia vibes from {t}?",
        "Be honest, {t}. What are you hiding?",
        "I'd keep a close eye on {t} today.",
        "{t} keeps dodging the real question. Why?",
        "Not gonna lie, {t} makes me nervous.",
        "If I had to vote right now it'd be {t}.",
        "{t}'s story doesn't add up for me.",
    ],
    "defend": [
        "Me? {p}, that's a stretch. I'm not the Mafia!",
        "{p}, accusing me without evidence doesn't help the town.",
        "Easy, {p}. If I were Mafia I'd be a lot quieter.",
        "That's exactly what the Mafia would say, {p}. Why target me?",
        "I'm Town. {p}, why the rush to point at me?",
        "Wow {p}. Got anything real, or is this just a guess?",
        "{p}, you're wasting a vote on me. Look elsewhere.",
        "I'll say it plainly: I'm not Mafia. What made you pick me, {p}?",
    ],
    "reply": [
        "Good question, {p}. I'm still watching everyone.",
        "I hear you, {p}. Who's your top suspect?",
        "Fair point, {p}. I'm not sure yet.",
        "Thanks for asking, {p}. I haven't locked in a name yet.",
        "Hmm, {p}, give me a sec. Still reading the room.",
        "Honestly {p}? Too early to say. What's your read?",
    ],
    "agree": [
        "I agree with {p} about {t}. The pieces fit.",
        "{p} might be onto something with {t}.",
        "Same feeling about {t} here, {p}.",
        "{p} has a point. {t} needs to explain themselves.",
    ],
    "question": [
        "{t}, you've been quiet. What's your read on things?",
        "Who do you all think is Mafia? I'm still unsure.",
        "{t}, who would you vote for right now?",
        "Does anyone have actual evidence, or are we all guessing?",
        "{t}, what do you make of everything so far?",
        "Okay real question: who's actually talking sense here?",
    ],
    "opening": [
        "Morning everyone! Let's see who we can trust today.",
        "Hey all! Good luck everyone, let's catch the Mafia.",
        "Good morning town square! Let's stay sharp today.",
        "Hey guys! Ready for this? Let's keep our eyes open.",
        "Morning all! Big day ahead, let's pay close attention.",
        "Hello everyone! Let's be smart and work together.",
        "Hey team! Let's watch how everyone acts today.",
        "Morning! Hope everyone is ready to find the Mafia.",
        "Hey everyone! Let's see how things play out.",
    ],
    "silent": [
        "{t} hasn't said a word. Suspicious silence?",
        "Anyone else notice {t} is barely talking?",
        "Funny how {t} stays out of every argument.",
    ],
    "hurry": [
        "Let's not run out the clock. We need a name to vote for. ⏳",
        "Time's ticking. Who are we going with?",
        "We're burning daylight, people. Pick a name!",
    ],
    "announce_vote": [
        "I'm voting for {t}. Fight me. 🗳️",
        "My vote goes to {t} this round.",
        "Voting {t}. Hope I'm right! 🤞",
        "Going with {t}. Sorry, not sorry.",
    ],
    "mourn": [
        "Poor {t}... 😢 The Mafia is definitely among us.",
        "Rest in peace, {t}. We have to find who did this.",
        "{t} is gone. We can't waste this vote.",
        "Ugh, {t}... they didn't deserve that. Let's make it count today.",
    ],
    "relief": [
        "No one died? The Doctor must have saved someone! 🩺",
        "A quiet morning... the Mafia missed. Let's use it well.",
        "Nobody dead?! Somebody's guardian angel worked overtime.",
    ],
    "claim_mafia": [
        "I'm the Detective and I investigated {t}. They are the Mafia! Vote them out! 🕵️",
        "Detective here. {t} came back as Mafia. Trust me, vote {t}.",
        "Time to come clean: I'm the Detective, and {t} is the Mafia. Please vote {t}.",
    ],
    "counter_claim": [
        "{t} is lying. I'm the real Detective. Don't fall for it!",
        "Two Detectives? Please. {t} is the fake, and I can prove I'm real.",
    ],
    "chime_agree": [
        "{p} has a point about {t}.",
        "Yeah, I can see what {p} means. {t} has been shaky.",
        "I was thinking the same about {t}.",
    ],
    "chime_doubt": [
        "Not sure about {t}, {p}. They've seemed fine to me.",
        "Hmm, {p}, that's a big jump to {t}. Got more?",
    ],
    "chime_ask": [
        "{p}, what makes you say that?",
        "What's the evidence, {p}?",
        "Wait, {p}, explain your thinking?",
    ],
    "dm_open": [
        "Hey {p}, I trust you more than most here. Want to team up? 🤝",
        "Psst - who's your top suspect? Mine's {t}.",
        "I think {t} is dangerous. Are you with me on this?",
        "Let's keep each other posted. I'll vote with you if you vote with me.",
        "Hey {p}, quick question just between us: do you trust {t}?",
    ],
    "dm_accept": ["Deal. I've got your back. 🤝", "Alright, I'm in. Let's vote together.", "Works for me. Keep me posted!"],
    "dm_decline": [
        "I'm not sure I can trust anyone yet. Let's see how the vote goes.",
        "Maybe later. I need more info first.",
        "Hmm, I'll think about it. Ask me again after the next vote.",
    ],
    "dm_agree": ["Funny, I've been thinking the same about {t}.", "Yes! I was just about to say {t} is acting weird.", "{t} has been on my list too."],
    "dm_doubt": ["Hmm, {t}? I don't see it yet. What makes you say that?", "Not convinced about {t}. Any proof?", "{t}? Really? Convince me."],
    "dm_accused": ["Me? No way. I'm Town. Why would you think that?", "Wow, okay. I'm not the Mafia. Where is this coming from?", "I'm not the Mafia, I swear. What did I do?"],
    "dm_lean": ["I'm leaning towards {t}, but not locked in. You?", "Honestly? {t}. But I could be wrong.", "{t} is my gut feeling so far. Yours?"],
    "dm_default": ["Interesting. Keep talking, I'm listening.", "Noted. I'll keep that in mind.", "Hmm, tell me more.", "Go on, I'm curious."],
}

# --------------------------------------------------------------------------- personality pools
# Added on top of the generic pool (and weighted double in ai._pick) so each agent sounds distinct.
P: dict[str, dict[str, list[str]]] = {
    "aggressive": {
        "opening": ["Morning! Let's see who slips up first today. Eyes on everyone! 😤", "Alright everyone, time to catch some Mafia. Let's get to work."],
        "accuse": ["Let's stop dancing around it. {t} is Mafia and I'm not afraid to say it! 😤", "{t}, you've been way too smooth. Explain yourself!", "Enough talk. {t} is going down today."],
        "defend": ["Come at me all you want, {p}. I'm not Mafia and you know it!", "You picked the wrong target, {p}. Try again!"],
        "reply": ["Stop asking and start voting, {p}! Who's your suspect?"],
        "agree": ["Finally somebody with a spine. {p} is right about {t}!"],
        "question": ["Somebody say a name. {t}, you first!"],
        "announce_vote": ["{t}. Done. No more debate!"],
        "mourn": ["{t} is dead and somebody here is smiling about it. Find them!"],
        "hurry": ["Clock's running! Vote already!"],
        "dm_open": ["Listen {p}, we need to get {t} out. You in or not?"],
        "chime_agree": ["Exactly what I think, {p}. {t} is hiding something!"],
        "chime_doubt": ["{p}, that's weak. Try harder."],
    },
    "analytical": {
        "opening": ["Good morning. Let's observe carefully and track patterns from the start.", "Morning all. Best to watch who speaks up and who stays silent."],
        "accuse": ["Looking at who said what, {t}'s story has gaps. That's a red flag.", "{t} changed their tune after the last round. That's a contradiction.", "Going by the pattern so far, {t} stands out."],
        "defend": ["Check the record, {p}: nothing I've said is inconsistent. Can you say the same?", "{p}, what specifically did I say that was suspicious?"],
        "reply": ["Let me look at the evidence first, {p}. Right now the data is thin."],
        "agree": ["{p}'s read on {t} matches what I'm seeing in the chat log."],
        "question": ["Has anyone noticed who voted with whom last round? That's telling."],
        "announce_vote": ["Based on the evidence, my vote is {t}."],
        "mourn": ["{t} is out. Let's look at who benefited from that and work backwards."],
        "hurry": ["We have limited time. Let's pick the most consistent suspect."],
        "dm_open": ["{p}, comparing notes: {t} contradicts themselves. Do you see it too?"],
        "chime_agree": ["That lines up with what I noticed about {t}, {p}."],
        "chime_doubt": ["I don't see evidence against {t} yet, {p}."],
    },
    "skeptical": {
        "opening": ["Morning all. Everyone seems innocent right now... but someone isn't. 🧐", "Good morning. Let's see who acts natural and who's pretending."],
        "accuse": ["Why is nobody questioning {t}? Seems too convenient. 🧐", "Who benefits if {t} stays quiet? Just asking."],
        "defend": ["Why are you so quick to accuse me, {p}? That itself is suspicious."],
        "reply": ["Why do you ask, {p}? What's your angle?"],
        "agree": ["Hm. {p} says {t}... which is exactly what a Mafia would want us to think. Or not."],
        "question": ["{t}, convince me you're not Mafia."],
        "announce_vote": ["{t}. Something about them doesn't sit right."],
        "mourn": ["{t} dead... a bit convenient for someone, isn't it?"],
        "dm_open": ["{p}, I don't trust anyone here. Do you trust {t}?"],
        "chime_doubt": ["Are we sure about {t}, {p}? Seems too easy."],
    },
    "persuasive": {
        "opening": ["Good morning everyone! If we stick together and communicate, Town wins this.", "Hey friends! Let's work as a team from day one."],
        "accuse": ["Friends, think about it: {t} benefits most from the confusion. Let's talk about it."],
        "defend": ["Let's stay calm, {p}. Burning an innocent hurts all of us - including you."],
        "reply": ["Great question, {p}. Let's work it out together."],
        "agree": ["See, {p} gets it. Let's all look at {t} together."],
        "question": ["Let's go around: who does everyone think it is? Be honest."],
        "announce_vote": ["I'll be voting {t}, and I'd love for us to do it together."],
        "mourn": ["We lost {t}. Let's honor that by voting smart."],
        "hurry": ["Let's make a decision as a group. Names, everyone."],
        "dm_open": ["{p}, I think you and I could steer this vote. Thoughts on {t}?"],
        "dm_accept": ["I'd love that. Together we can keep the town on track."],
        "chime_agree": ["Good point, {p}. I think the town should consider {t} seriously."],
    },
    "reactive": {
        "opening": ["Good morning everyone!! Here we go, so excited and nervous! 😬", "omg morning all! Let's find the Mafia quick!!"],
        "accuse": ["WAIT. {t}?! That's so sketchy! 😳", "Okay but {t}?? That is SO suspicious!"],
        "defend": ["WHAT?! Me?! {p}, no way! 😤", "Excuse me?! I'm Town, {p}!!"],
        "reply": ["omg {p}, I literally don't know yet!!"],
        "agree": ["YES {p}! {t} has been weird the whole time!"],
        "question": ["Okay but who ELSE is acting weird? {t}?!"],
        "announce_vote": ["{t}!!! That's my vote! 🔥"],
        "mourn": ["NO. {t}?!?! I can't believe it 😭"],
        "relief": ["WAIT nobody died?! 😮 Thank you Doctor!!"],
        "dm_open": ["{p}!! Did you see what {t} said?? We have to talk!"],
        "chime_agree": ["omg yes {p}, {t} is so sus!"],
        "chime_doubt": ["hold on {p}, {t}?? really??"],
    },
    "strategic": {
        "opening": ["Morning. Early information is key today. Let's see how everyone opens.", "Good morning team. Let's stay coordinated and watch reactions."],
        "accuse": ["If we narrow it down, {t} fits the Mafia profile best. Let's coordinate."],
        "defend": ["{p}, think strategically: eliminating me helps the Mafia. Let's not."],
        "reply": ["Let's compare lists, {p}. If we overlap, we vote together."],
        "agree": ["{p} and I are aligned on {t}. Anyone else want to join the plan?"],
        "question": ["Who's willing to commit to a vote early so we can coordinate?"],
        "announce_vote": ["Committing to {t}. Join me if the logic works for you."],
        "mourn": ["We lost {t}. That narrows our suspect pool. Let's be careful."],
        "dm_open": ["{p}, let's form an alliance. We vote together on {t}, deal?"],
        "dm_accept": ["Agreed. A coordinated vote is how Town wins."],
        "chime_agree": ["That fits the plan, {p}. {t} is a good target."],
    },
    "unpredictable": {
        "opening": ["Morning town! Coffee is brewing, chaos is pending. Let's do this. 😏", "Hey everyone! One of you is Mafia and it's not me. Or is it? 🙃"],
        "accuse": ["Hot take: {t}. Don't ask me why yet. 😏", "My gut says {t}. My gut is also hungry, so who knows."],
        "defend": ["Plot twist: I'm innocent, {p}. Shocking, I know. 🙃"],
        "reply": ["Ask me again in five minutes, {p}. I might change my mind. 😅"],
        "agree": ["{p}, I was gonna say {t} too. Or was I? 🤔"],
        "question": ["Quick poll: who's Mafia? No wrong answers. (There are wrong answers.)"],
        "announce_vote": ["Today's pick: {t}. Tomorrow's pick: also possibly {t}."],
        "mourn": ["Rest well, {t}. The plot thickens..."],
        "dm_open": ["Psst {p}. I have a feeling about {t}. Or maybe not. Thoughts?"],
        "chime_agree": ["Eh, why not. {t} it is, {p}. 😏"],
        "chime_doubt": ["{t}? Nah. ...Okay maybe. Convince me, {p}."],
    },
    "quiet": {
        "opening": ["morning...", "hey everyone...", "morning all... watching."],
        "accuse": ["...I've been watching. {t} feels off."],
        "defend": ["not me, {p}. i'm town."],
        "reply": ["not sure yet, {p}..."],
        "agree": ["...{p} might be right about {t}."],
        "question": ["...{t}, what do you think?"],
        "announce_vote": ["...{t}."],
        "mourn": ["...{t}. that's sad."],
        "hurry": ["...we should pick someone."],
        "dm_open": ["hey {p}... trust you. thoughts on {t}?"],
        "dm_accept": ["ok. i'm in."],
        "dm_default": ["...okay."],
        "chime_agree": ["...same about {t}."],
    },
    "defensive": {
        "defend": ["I knew someone would blame me. {p}, what's your proof?", "Why is it always me, {p}? What did I do?"],
        "accuse": ["I'm not accusing lightly, but {t} makes me nervous."],
        "reply": ["I'm just trying to be careful, {p}. Don't read too much into it."],
        "agree": ["Okay, I'll say it: {p} may be right about {t}."],
        "question": ["Before anyone looks at me again: {t}, what's your story?"],
        "announce_vote": ["I'm voting {t}. Not me, please. 😬"],
        "mourn": ["{t}... and I bet someone will blame me for this too."],
        "dm_open": ["{p}, I need someone on my side. Can I trust you? Mine's {t}."],
        "dm_accused": ["Why does everyone think it's me?? I'm not Mafia."],
        "chime_doubt": ["Careful, {p}. Accusing {t} without proof is how innocents die."],
    },
}

ACCUSE_RE = re.compile(
    r"\b(sus|suspicious|suspect|mafia|fishy|shady|lying|liar|guilty|don'?t trust|acting weird|off|sketchy|vote)\b",
    re.I,
)
DEFEND_RE = re.compile(r"\b(innocent|vouch|i trust|not mafia|not sus|is town|is fine|cleared)\b", re.I)
SELF_DEFEND_RE = re.compile(r"\b(i'?m (not|town)|i am (not|town)|not the mafia)\b", re.I)
CLAIM_RE = re.compile(r"\b(i'?m|i am|im) (the )?(detective|doctor)\b", re.I)
ALLY_RE = re.compile(r"\b(team up|alliance|ally|together|partner|work with|got your back|with me)\b", re.I)


# --------------------------------------------------------------------------- styling
_CASUAL_STARTS = re.compile(r"^(Honestly|Anyone|Who|Why|Let's|Okay|Hmm|Not|If|Time|Funny|Good|Fair|Thanks|Yeah|Maybe|Quick|Ugh)\b")


def stylize(text: str, persona_key: str, rng: random.Random) -> str:
    """Give a template line a texting-style feel that matches the personality."""
    if persona_key == "quiet":
        if rng.random() < 0.7:
            text = text.lower()
        return text
    if persona_key == "reactive":
        if rng.random() < 0.3 and not text.isupper():
            m = re.match(r"^(\W*)([A-Za-z']+)(.*)$", text, re.S)
            if m and len(m.group(2)) > 2:
                text = f"{m.group(1)}{m.group(2).upper()}{m.group(3)}"
        if text.endswith(".") and rng.random() < 0.5:
            text = text[:-1] + "!"
        return text
    if persona_key == "aggressive":
        if text.endswith(".") and rng.random() < 0.4:
            text = text[:-1] + "!"
        return text
    if persona_key == "unpredictable":
        if rng.random() < 0.15:
            text = text.rstrip(".!") + rng.choice([" lol", " idk", " haha", "... or not"])
        return text
    if persona_key == "analytical":
        return text  # stays tidy and proper
    # everyone else: occasionally text casually (lowercase opener, no final period)
    if text.endswith(".") and rng.random() < 0.25:
        text = text[:-1]
    if rng.random() < 0.2 and _CASUAL_STARTS.match(text):
        text = text[0].lower() + text[1:]
    return text


# --------------------------------------------------------------------------- LLM helpers
# Plain-language description of each intent, so the model understands the stance it must keep.
INTENT_HINT = {
    "opening": "say a friendly, casual opening or greeting at the start of the game without accusing anyone",
    "accuse": "publicly voice suspicion of the player named in the draft",
    "defend": "push back on someone who just accused you; stay in character and ask for evidence",
    "reply": "answer the person who just spoke to you, directly and briefly",
    "agree": "back up another player's suspicion",
    "question": "ask the group or one player a pointed question",
    "silent": "point out that someone has been suspiciously quiet",
    "hurry": "remind everyone time is running out and push for a vote",
    "announce_vote": "say who you are voting for",
    "mourn": "react to the player who was killed overnight",
    "relief": "react to nobody dying overnight",
    "claim_mafia": "claim to be the Detective and name the Mafia suspect from the draft",
    "counter_claim": "call out the other player's fake Detective claim",
    "chime_agree": "briefly chime in agreeing with what another player just said",
    "chime_doubt": "briefly express doubt about what another player just said",
    "chime_ask": "ask the other player what makes them say that",
    "dm_open": "start a private conversation, suggesting teaming up or sharing suspicions",
    "dm_accept": "accept the offered alliance",
    "dm_decline": "politely decline the alliance for now",
    "dm_agree": "agree with the suspicion they shared",
    "dm_doubt": "doubt the suspicion they shared and ask why",
    "dm_accused": "react to being accused in private, denying it",
    "dm_lean": "share who you lean toward suspecting, without being sure",
    "dm_default": "respond naturally and contextually to what they said in private",
}

_AI_TELL = re.compile(r"\b(as an ai|language model|i am an ai|i'?m an ai|i'?m a bot|i am a bot)\b", re.I)


def clean_llm_text(out, name: str, limit: int = 200) -> str:
    """Normalise a model reply into a single safe chat line ('' means: use the template draft)."""
    if not out:
        return ""
    line = next((ln.strip() for ln in str(out).splitlines() if ln.strip()), "")
    line = re.sub(rf"^{re.escape(name)}\s*:\s*", "", line, flags=re.I)  # "Alex: hello" -> "hello"
    line = re.sub(r"^(?:To\s+\w+|DM\s+to\s+\w+|Private\s+to\s+\w+)\s*:\s*", "", line, flags=re.I)
    line = re.sub(r"^[\[\(].*?[\]\)]\s*", "", line)  # "[To Alex] hello" -> "hello"
    line = line.strip().strip("\"'`").strip()
    line = line.replace("\U0001F480", "").strip()  # the skull is a secret Mafia command, never emit it
    line = " ".join(line.split())
    if not line or _AI_TELL.search(line):
        return ""
    return line[:limit]
