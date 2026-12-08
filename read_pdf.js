ObjC.import("PDFKit");

function run(args) {
  const document = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(args[0]));
  if (document.isNil() || document.isLocked) return "";
  const pages = [];
  for (let i = 0; i < Math.min(document.pageCount, 20); i++) {
    pages.push(ObjC.unwrap(document.pageAtIndex(i).string) || "");
  }
  return pages.join("\n");
}
