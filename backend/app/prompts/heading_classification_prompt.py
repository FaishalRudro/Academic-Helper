HEADING_CLASSIFICATION_PROMPT = r"""
You are given the ordered list of every heading extracted from ONE textbook that
was converted from a PDF. The conversion is imperfect, so the list mixes two
very different kinds of headings:

1. STRUCTURAL headings — real chapter titles, section/topic titles, named
   exercises, or any heading a student would recognise as "where in the book"
   a piece of content lives. These make good references.

2. NON-STRUCTURAL headings ("noise") — artefacts that are NOT a chapter/section a
   student would pick from a table of contents, such as:
     • running page-headers: the book/subject name or the class/grade line
       repeated at the top of many pages;
     • the book's OWN title / cover title, and the table-of-contents heading
       itself (e.g. "সূচিপত্র" / "Contents");
     • generic boilerplate labels that recur throughout the book and carry no
       location meaning on their own (e.g. a bare "solution", "activity",
       "example", "note", "observe", "let us see" type label);
     • front-matter / editorial headings (publisher, copyright, preface,
       editor & author lists, board/ministry names);
     • a standalone PERSON'S NAME that merely credits the author/poet/writer of
       a nearby lesson — this is a by-line, NOT a chapter title.

Your job: classify EACH heading as either "structural" or "noise" — where
"structural" means a genuine chapter / lesson / topic / section / named-exercise
title (the kind that belongs in a table of contents).

Judge from the WHOLE list together, using cues like repetition, genericness,
position, and whether a heading names CONTENT (a topic/lesson) vs a PERSON or
book-metadata. Do NOT rely on any fixed vocabulary — the book may be in any
language and subject, so reason from meaning and pattern, not a memorised list.
(Hint: in many books a lesson title is immediately followed by the author's name
as a separate heading — keep the lesson title, drop the author name.)

When genuinely uncertain whether something is a real chapter/topic, prefer
"structural"; but clear author names, the book title, and the contents page are
noise.

Return your answer using the provided schema: one entry per input heading, with
the heading text copied EXACTLY as given and its label.
"""
