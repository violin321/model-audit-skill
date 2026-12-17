ObjC.import('AppKit')
function run(argv) {
    const text = $(argv[1])
    const attrs = $.NSMutableDictionary.alloc.init
    attrs.setObjectForKey($.NSFont.systemFontOfSize(28), $.NSFontAttributeName)
    attrs.setObjectForKey($.NSColor.blackColor, $.NSForegroundColorAttributeName)
    const rect = text.boundingRectWithSizeOptionsAttributes($.NSMakeSize(1152, 20000), 1, attrs)
    const height = Math.ceil(rect.size.height) + 96
    const image = $.NSImage.alloc.initWithSize($.NSMakeSize(1248, height))
    image.lockFocus
    $.NSColor.whiteColor.set
    $.NSRectFill($.NSMakeRect(0, 0, 1248, height))
    text.drawInRectWithAttributes($.NSMakeRect(48, 42, 1152, height-84), attrs)
    image.unlockFocus
    const bitmap = $.NSBitmapImageRep.imageRepWithData(image.TIFFRepresentation)
    bitmap.representationUsingTypeProperties(4, $({})).writeToFileAtomically(argv[0], true)
}
