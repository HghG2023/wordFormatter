# PDR actual DOCX visual validation

## Method

The original and each candidate were opened read-only by Microsoft Word 16 and exported to PDF. Poppler rasterized all pages at 144 DPI. A deterministic Pillow comparator measured thresholded pixel differences and created original/rebuilt/difference triptychs. All original pages and every changed-page triptych were inspected.

## Iteration history

1. Candidate 1 applied 41 exact whitespace edits plus 18 structurally eligible blank deletions. Structure and business content passed, but 35 pages changed and page groups 78–82, 110–116, and 148–152 showed broad reflow. Candidate rejected.
2. Candidate 2 disabled blank deletion. Changes fell to 11 pages, with 246 pages pixel-identical. Inspection found page 224 table-header text `定 义`; the gap may represent manual letter spacing, so table-header internal cleanup was tightened.
3. Final candidate applied 39 exact whitespace edits and preserved two table-header findings. It retained 257 A4 pages; 247 pages are pixel-identical and 10 contain only localized authorized changes. Maximum changed area is 1.763224%. Existing blank pages 68, 96, and 147 remain identical; no new blank page, clipping, overlap, missing object, or table overflow was observed.

## Accepted changed pages

`8, 12, 13, 18, 20, 119, 223, 234, 242, 252`

The largest region is the bottom/top continuation around pages 12–13; inspection confirmed the same business text and table placement with only local line positioning. Pages 223, 234, and 252 reflect removal of visible redundant spaces in ordinary technical paragraphs. Page 242 changes only 48 thresholded pixels.
