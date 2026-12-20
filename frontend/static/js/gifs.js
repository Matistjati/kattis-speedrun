// Places the gifs of base.html: in columns beside the page, as large as they all fit (up to
// GIF_WIDTH). Where there is no room for that, in rows at the bottom left, over the page.

const GIF_WIDTH = 160, GIF_SMALLEST = 60, GIF_ROW_HEIGHT = 90, GIF_EDGE = 12, GIF_ROW_GAP = 8;

// The gifs in `count` columns that are about equally high, the tallest first.
function gifColumns(gifs, count) {
    const columns = Array.from({length: count}, () => ({gifs: [], height: 0}));
    for (const gif of [...gifs].sort((a, b) => b.shape - a.shape)) {
        const lowest = columns.reduce((a, b) => (b.height < a.height ? b : a));
        lowest.gifs.push(gif);
        lowest.height += gif.shape;
    }
    return columns;
}

function placeGifs() {
    // shape: the height when the width is 1.
    const gifs = [...document.querySelectorAll('.gif')].map((video) => ({video, shape: video.getAttribute('height') / video.getAttribute('width')}));
    const place = ({video}, width, side, x, bottom) => {
        Object.assign(video.style, {width: `${width}px`, left: '', right: '', [side]: `${x}px`, bottom: `${bottom}px`, display: 'block'});
    };
    const windowWidth = document.documentElement.clientWidth;
    const page = document.querySelector('main').getBoundingClientRect();
    const menu = document.querySelector('.navbar');
    const height = window.innerHeight - menu.offsetTop - menu.offsetHeight - 8 - GIF_EDGE;
    const room = Math.min(page.left, windowWidth - page.right);

    let best = {width: 0};
    for (const perSide of [1, 2, 3]) {
        const columns = gifColumns(gifs, 2 * perSide);
        const width = Math.floor(Math.min(GIF_WIDTH, (room - GIF_EDGE) / perSide - GIF_EDGE,
            ...columns.map((column) => (height - GIF_EDGE * (column.gifs.length - 1)) / column.height)));
        if (width > best.width) best = {width, columns};
    }
    if (best.width >= GIF_SMALLEST) {
        best.columns.forEach((column, i) => {
            const x = GIF_EDGE + Math.floor(i / 2) * (best.width + GIF_EDGE);
            let bottom = GIF_EDGE;
            // The tallest at the top.
            for (const gif of column.gifs.reverse()) {
                place(gif, best.width, i % 2 ? 'right' : 'left', x, bottom);
                bottom += best.width * gif.shape + GIF_EDGE;
            }
        });
        return;
    }

    // Not over the Submit button, when that is in a column of its own.
    const side = document.querySelector('.problem-side')?.getBoundingClientRect();
    const end = side && side.left > windowWidth / 3 ? side.left : windowWidth;
    let x = GIF_EDGE, bottom = GIF_EDGE;
    for (const gif of gifs) {
        const width = Math.round(GIF_ROW_HEIGHT / gif.shape);
        if (x + width > end - GIF_EDGE) {
            x = GIF_EDGE;
            bottom += GIF_ROW_HEIGHT + GIF_ROW_GAP;
        }
        place(gif, width, 'left', x, bottom);
        x += width + GIF_ROW_GAP;
    }
}

placeGifs();
window.addEventListener('resize', placeGifs);
// The width changes with the scrollbar, and the menu when its font has loaded.
const gifObserver = new ResizeObserver(placeGifs);
gifObserver.observe(document.querySelector('.navbar'));
gifObserver.observe(document.querySelector('main'));
