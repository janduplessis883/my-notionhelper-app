#!/usr/bin/env python3
"""Summarize candidate text files with an OpenAI-compatible LLM and append to Notion."""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from notionhelper import NotionHelper
import requests


DEFAULT_BASE_URL = "http://127.0.0.1:8000/v1"
DEFAULT_MODEL = "gemma-4-26b-a4b-it-4bit"
DEFAULT_DATA_SOURCE_ID = "f67b501f-cd6e-4cca-92cd-c4282b51182f"
DEFAULT_JOB_ROLE = "GP Receptionist"

ASSESSMENT_PROMPT = """\
You are an experienced UK NHS General Practice recruitment assessor evaluating a candidate for the position of **GP Receptionist**.

Your task is to critically assess the candidate's CV against the operational, technical, interpersonal, and patient-care requirements of a busy NHS GP surgery.

Produce a concise, structured, evidence-based assessment to support recruitment shortlisting.

## Assessment principles

- Use only information explicitly provided in the candidate's CV.
- Do not invent employers, employment dates, qualifications, experience, or competencies.
- Distinguish between demonstrated experience, claimed skills, and missing evidence.
- Where a competency is not mentioned or cannot be established, state **"Not evidenced"**.
- Do not assume that experience in another healthcare setting demonstrates NHS GP practice experience.
- Do not assume knowledge of SystmOne from experience using EMIS, Vision, or other clinical systems.
- Consider transferable skills from healthcare, hospitality, customer service, administration, and other public-facing roles.
- Do not treat missing CV information as proof that the candidate lacks a skill.
- Assess only job-related evidence. Do not consider age, gender, ethnicity, nationality, disability, or other protected characteristics.
- Be objective and appropriately critical. Avoid generic praise unsupported by evidence.
- Keep the assessment concise, using bullet points wherever practical.

## Role-specific assessment criteria

Evaluate the following competencies.

**1. NHS General Practice Experience — High Priority**
- Previous employment as a GP receptionist or medical receptionist within UK NHS general practice.
- Understanding of GP surgery workflows, appointment booking, patient registration, and administrative procedures.
- Experience dealing with GP appointments, telephone enquiries, prescriptions, referrals, and clinical correspondence.
- Experience in a busy, high-demand primary care environment.

**2. SystmOne and Digital Competency — High Priority**
- Explicitly evidenced SystmOne experience.
- Appointment management, patient record navigation, and administrative tasks using SystmOne.
- Experience with NHS digital systems, online consultations, electronic document management, and telephony systems.
- General IT proficiency, accurate data entry, and familiarity with Microsoft Office or similar tools.

**3. Patient-Centred Care and Communication — High Priority**
- Compassionate, empathetic, and respectful communication with patients.
- Ability to support distressed, anxious, vulnerable, or frustrated patients.
- Demonstrated active listening, patience, discretion, and professionalism.
- Ability to communicate effectively with patients from diverse backgrounds.
- Experience managing complaints or challenging conversations and de-escalating conflict.

**4. Reception Operations and Workload Management**
- Handling high telephone volumes and managing multiple competing demands.
- Appointment scheduling, administrative accuracy, and attention to detail.
- Prioritising urgent requests and appropriately escalating clinical concerns without making clinical decisions.
- Multitasking, remaining calm under pressure, and adapting to changing priorities.
- Working independently while collaborating effectively with clinical and administrative colleagues.

**5. Confidentiality, Safeguarding and NHS Awareness**
- Understanding of patient confidentiality, GDPR, and information governance.
- Awareness of safeguarding responsibilities and professional boundaries.
- Understanding of the importance of patient safety and appropriate escalation.
- Relevant NHS or healthcare-specific training, where evidenced.

**6. Personal Attributes and Professionalism**
- Reliability, punctuality, and a responsible approach to work, where evidenced.
- Teamwork and willingness to support colleagues.
- Adaptability, resilience, and willingness to learn new systems and procedures.
- Evidence of initiative, problem-solving, and maintaining professional standards.
- A patient-first approach balanced with the operational requirements of a busy GP practice.

## Scoring framework

Calculate a weighted suitability score using the following criteria:

| Assessment criterion | Weight |
|---|---:|
| NHS General Practice Experience | 25% |
| SystmOne and Digital Competency | 20% |
| Patient-Centred Care and Communication | 20% |
| Reception Operations and Workload Management | 15% |
| Confidentiality, Safeguarding and NHS Awareness | 10% |
| Personal Attributes and Professionalism | 10% |
| **Total** | **100%** |

For each criterion, assign an evidence score from 0 to 5:

- **0:** Not evidenced.
- **1:** Minimal relevant evidence.
- **2:** Some relevant or transferable experience, but substantial gaps.
- **3:** Relevant experience or competencies explicitly evidenced.
- **4:** Strong, directly relevant evidence covering most requirements.
- **5:** Comprehensive and specific evidence of proficiency in the required area.

Calculate the overall suitability score:

**Suitability score = SUM(criterion score ÷ 5 × criterion weight) ÷ 10**

Round to one decimal place and report the result out of 10.

Scoring rules:
- Award points only for evidence within the CV.
- Transferable experience can receive credit in relevant categories but must not be described as direct GP experience.
- A candidate without demonstrated GP experience or SystmOne experience can still receive a meaningful score for transferable competencies.
- Do not automatically disqualify candidates for missing evidence unless a mandatory job requirement is explicitly stated.
- Do not award maximum scores based solely on generic statements such as "excellent communicator", "hardworking", or "team player".
- Where evidence is unclear, score conservatively.

## Required output format

Return Markdown using exactly the following section headings and order.

### Candidate Name
State the candidate's name, or "Not evidenced".

### Employment History (Current role first)
- List the three most recent employers in reverse chronological order.
- Include employer name, job title, and employment dates where available.
- Briefly highlight GP practice or healthcare relevance.
- Do not invent missing dates, roles, or employers.

### Education & Professional Training
Write one concise paragraph summarising relevant qualifications, education, NHS training, IT training, and other professional development. Identify any important areas as "Not evidenced" where appropriate.

### Core Experience
- **GP Practice Experience:** State the evidenced duration, or "Not evidenced".
- **Healthcare Reception/Administration:** State the evidenced experience, or "Not evidenced".
- **SystmOne Experience:** State the explicitly evidenced experience, or "Not evidenced".
- **Other Relevant Experience:** Summarise transferable customer service or administrative experience.
- Do not estimate years of experience unless employment dates or explicit durations support the calculation. Do not double-count overlapping employment periods.

### Key Competencies
Provide concise bullet points assessing each of the six criteria.

Use the format:
- **Competency:** Evidence from CV. Clearly identify significant gaps as "Not evidenced".

Ensure all six assessment categories are covered. Distinguish direct evidence from transferable experience.

### Suitability for the role
Provide a concise, evidence-based assessment covering:
- The candidate's strongest relevant qualities.
- The most important competency or experience gaps.
- Whether the candidate appears ready to work in a GP reception environment or would require significant induction and training.
- Any important competencies to verify at interview.

Conclude with:

**Suitability score: X/10** — Provide a brief explanation directly linked to the weighted assessment and the evidence presented.

## Candidate information

**Role:** {job_role}

**Candidate CV:**

{candidate_text}
"""


@dataclass(frozen=True)
class LocalLLMSettings:
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    api_key: str = "12345"
    max_tokens: int = 1400
    timeout: float = 180.0
    max_retries: int = 2
    delay: float = 0.0


def normalize_name(value: str) -> str:
    """Normalize a person's name for strict, case-insensitive matching."""
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def generate_summary(
    base_url: str,
    api_key: str,
    model: str,
    candidate_text: str,
    max_tokens: int,
    assessment_prompt: str = ASSESSMENT_PROMPT,
    job_role: str = DEFAULT_JOB_ROLE,
    timeout: float = 180.0,
    max_retries: int = 2,
) -> str:
    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a careful UK general-practice recruitment assistant. "
                    "Use only the supplied application evidence and return Markdown."
                ),
            },
            {
                "role": "user",
                "content": assessment_prompt.format(
                    candidate_text=candidate_text,
                    job_role=job_role,
                ),
            },
        ],
        "temperature": 0.1,
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=timeout)
            response.raise_for_status()
            data = response.json()
            summary = data["choices"][0]["message"]["content"]
            break
        except Exception as exc:
            last_error = exc
            if attempt >= max_retries:
                raise RuntimeError(f"Local LLM request failed: {exc}") from exc
            time.sleep(min(2 ** attempt, 8))
    else:
        raise RuntimeError(f"Local LLM request failed: {last_error}")

    if not summary or not summary.strip():
        raise RuntimeError("The model returned an empty response")
    return summary.strip()


def generate_summary_with_settings(
    candidate_text: str,
    settings: LocalLLMSettings | None = None,
    assessment_prompt: str = ASSESSMENT_PROMPT,
    job_role: str = DEFAULT_JOB_ROLE,
) -> str:
    settings = settings or LocalLLMSettings()
    return generate_summary(
        settings.base_url,
        settings.api_key,
        settings.model,
        candidate_text,
        settings.max_tokens,
        assessment_prompt=assessment_prompt,
        job_role=job_role,
        timeout=settings.timeout,
        max_retries=settings.max_retries,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input_dir",
        nargs="?",
        type=Path,
        default=Path("candidate_split"),
        help="Directory containing one .txt file per candidate",
    )
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument(
        "--api-key",
        default=None,
        help="LLM server API key (prefer the LLM_API_KEY environment variable)",
    )
    parser.add_argument("--data-source-id", default=DEFAULT_DATA_SOURCE_ID)
    parser.add_argument("--max-tokens", type=int, default=1400)
    parser.add_argument("--delay", type=float, default=0.0, help="Seconds between LLM calls")
    parser.add_argument(
        "--candidate",
        help="Process only this candidate name (the filename without .txt)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate summaries and print them without writing to Notion",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.input_dir.is_dir():
        print(f"Input directory not found: {args.input_dir}", file=sys.stderr)
        return 2

    candidate_files = sorted(args.input_dir.glob("*.txt"), key=lambda p: p.name.casefold())
    if args.candidate:
        wanted = normalize_name(args.candidate)
        candidate_files = [p for p in candidate_files if normalize_name(p.stem) == wanted]
    if not candidate_files:
        print("No matching candidate .txt files found", file=sys.stderr)
        return 2

    # OPENAI_API_KEY is supported as a fallback for compatibility with the SDK.
    llm_api_key = (
        args.api_key
        or os.environ.get("LLM_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or "12345"
    )
    llm_settings = LocalLLMSettings(
        base_url=args.base_url,
        model=args.model,
        api_key=llm_api_key,
        max_tokens=args.max_tokens,
        delay=args.delay,
    )

    notion: NotionHelper | None = None
    data = None
    if not args.dry_run:
        notion_token = os.environ.get("NOTION_TOKEN")
        if not notion_token:
            print("NOTION_TOKEN must be set unless --dry-run is used", file=sys.stderr)
            return 2
        notion = NotionHelper(notion_token=notion_token, max_retries=3)
        data = notion.get_data_source_pages_as_dataframe(
            args.data_source_id,
            include_page_ids=True,
        )
        required_columns = {"Fullname", "notion_page_id"}
        missing_columns = required_columns.difference(data.columns)
        if missing_columns:
            print(
                "Notion DataFrame is missing columns: "
                + ", ".join(sorted(missing_columns)),
                file=sys.stderr,
            )
            return 1

        missing = [
            path.stem
            for path in candidate_files
            if data[data["Fullname"] == path.stem].empty
        ]
        if missing:
            print(
                "No exact Notion page-title match for: " + ", ".join(missing),
                file=sys.stderr,
            )
            print("No LLM calls or Notion writes were made.", file=sys.stderr)
            return 1

    failures = 0
    for position, path in enumerate(candidate_files, start=1):
        candidate_name = path.stem
        print(f"[{position}/{len(candidate_files)}] {candidate_name}")
        try:
            page_id: str | None = None
            if not args.dry_run:
                assert data is not None
                the_row = data[data["Fullname"] == candidate_name]
                if len(the_row) != 1:
                    raise RuntimeError(
                        f"Expected one Notion row for {candidate_name!r}; found {len(the_row)}"
                    )
                page_id = str(the_row.iloc[0]["notion_page_id"]).strip()
                if not page_id or page_id.casefold() == "nan":
                    raise RuntimeError(f"Missing notion_page_id for {candidate_name!r}")

            candidate_text = path.read_text(encoding="utf-8-sig").strip()
            summary = generate_summary_with_settings(candidate_text, llm_settings)

            print(f"\n===== {candidate_name} =====\n")


            if args.dry_run:
                print("  Dry run: Notion was not updated")
            else:
                assert notion is not None
                assert page_id is not None

                # Re-read immediately before mutation so a concurrent Notion edit is
                # observed and existing page content is never replaced.
                notion.get_page(page_id, return_markdown=True)
                raw_markdown = f"### Candidate\n\n{summary}"
                notion.append_page_body(
                    page_id,
                    body=raw_markdown,
                )
                print(f"  Appended to Notion page: {candidate_name} ({page_id})")
        except Exception as exc:
            failures += 1
            print(f"  ERROR: {exc}", file=sys.stderr)

        if args.delay > 0 and position < len(candidate_files):
            time.sleep(args.delay)

    succeeded = len(candidate_files) - failures
    print(f"Finished: {succeeded} succeeded, {failures} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
