# Importing customers from a CSV file

## File requirements

The file must be UTF-8 encoded, use commas between columns, and have a header row. Required columns: **name** and **email**. The largest file we accept is 10 MB or 50,000 rows.

## The page freezes while uploading

Large files are processed in your browser before they are sent, and files near the size limit can make the page stop responding for a minute or more. Split the file into parts of 10,000 rows or fewer and upload them one at a time. If a small file freezes the page, try another browser and send us the file's row count.

## After the import

Rows with a missing or invalid email are skipped. You can download a report of skipped rows from **Imports > History**.
