import { connectSocket } from './socketio.js';

// refreshOpenResult and showProgress come from submission_result.js, renderQueue from queue_render.js; queue.html has already used it to draw
// the data the page was served with.
const socket = connectSocket([['queue_data', (data) => { renderQueue(data); refreshOpenResult(); }], ['submission_progress', showProgress]]);
socket.emit('get_queue_data');
