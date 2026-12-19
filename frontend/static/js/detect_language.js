// Which language code is written in, for the submit form.

// [language, how much it says, pattern]. Each counts once. 3 settles it by itself.
const SIGNS = [
    ['C++', 4, /^\s*#\s*include\s*<(bits\/stdc\+\+\.h|\w+)>/m],
    ['C++', 4, /^\s*#\s*include\s*<(std\w+|string|math|ctype|limits|assert|time)\.h>/m],
    ['C++', 3, /^\s*#\s*include\s*"/m],
    ['C++', 3, /\busing\s+namespace\s+std\b|\bstd::\w|\b(cin\s*>>|cout\s*<<)/],
    ['C++', 2, /\bint\s+main\s*\([^)]*\)\s*\{/],
    ['C++', 1, /\b(vector|pair|map|set)\s*<\s*\w|\btemplate\s*<|\bauto\s*[&\[]/],
    // With only C's headers, and nothing that C doesn't have.
    ['C', 7, /^\s*#\s*include\s*<(std\w+|string|math|ctype|limits|assert|time)\.h>(?![\s\S]*(#\s*include\s*<(\w+|bits\/.*)>|\bstd::|\bnamespace\b|\bcin\b|\bcout\b|\btemplate\b|\bclass\b|\bauto\b|\bbool\b|\bnullptr\b|\bnew\b|\w&\s*\w+[,)]|\b\w+\s+&\w+[,)]))/m],

    ['C#', 4, /^\s*using\s+System\b.*;/m],
    ['C#', 3, /\bConsole\.(Write|Read|In|Out|Open)/],
    ['C#', 1, /\bstatic\s+(async\s+)?(void|int|Task)\s+Main\s*\(/],
    ['Java', 4, /^\s*import\s+(static\s+)?java[x.]/m],
    ['Java', 3, /\bpublic\s+static\s+void\s+main\s*\(|\bSystem\.(out|in|err)\b/],
    ['Java', 1, /\bpublic\s+(final\s+)?class\s+\w+/],
    ['Kotlin', 4, /\bfun\s+main\s*\(/],
    ['Kotlin', 3, /\breadLine\(\)\s*!!|\breadln(OrNull)?\(\)|^\s*import\s+kotlin/m],
    ['Kotlin', 1, /^\s*(val|var)\s+\w+(\s*:\s*\w+)?\s*=/m],
    ['Rust', 4, /^\s*use\s+(std|core|alloc)::/m],
    ['Rust', 3, /\bfn\s+\w+\s*(<[^>]*>)?\s*\([^)]*\)\s*(->\s*[^{]+)?\{|\b(println|print|read|vec|format)!\s*[(\[]/],
    ['Rust', 2, /\blet\s+mut\s/],
    ['Go', 4, /^\s*package\s+main\b/m],
    ['Go', 3, /\bfunc\s+main\s*\(\s*\)|\bfmt\.(Scan|Print|Fscan|Fprint)/],
    ['Go', 1, /\w\s*:=\s*\S/],
    ['JavaScript (Node.js)', 4, /\brequire\s*\(\s*['"`](node:)?(fs|readline|os|path)['"`]\s*\)/],
    ['JavaScript (Node.js)', 3, /\bconsole\.log\s*\(|\bprocess\.std(in|out)\b/],
    ['JavaScript (Node.js)', 1, /^\s*(const|let|var)\s+[\w\[{]|=>\s*[{(\w]/m],
    ['PHP', 9, /^\s*<\?(php\b|=)/m],
    ['Perl', 4, /^\s*use\s+(strict|warnings|List::Util)\b/m],
    ['Perl', 3, /\bmy\s*[($@%]|<(STDIN|>)>|^\s*(chomp|print)\b.*[$@]\w/m],
    ['Perl', 1, /\$_\b|=~\s*[ms\/]/],
    ['Ruby', 3, /\bgets(\.|\s*$)|\.(each|times|map)\b.*(\bdo\b|\{)\s*\|/m],
    ['Ruby', 2, /^\s*(puts|require)\s/m],
    ['Ruby', 1, /^\s*end\b/m],
    ['Julia', 3, /\breadline\(\s*\)|\bparse\(\s*(Int|Float)\w*\s*,|\beachline\(/],
    ['Julia', 2, /^\s*(println\(|using\s+[A-Z]\w+\s*$)/m],
    ['Julia', 1, /^\s*end\b/m],
    ['Haskell', 4, /^main\s*(::\s*IO|=)/m],
    ['Haskell', 3, /^import\s+(qualified\s+)?(Data|Control|System|Text)\./m],
    ['Haskell', 1, /^\w+\s*::\s*\S.*->/m],
    ['Bash', 3, /^\s*(read\s+(-\w+\s+)*[a-z_]\w*(\s+\w+)*|fi|done|esac)\s*(;.*)?$/m],
    ['Bash', 2, /\$\(\(|\$\{\w+[^}]*\}|^\s*echo\s+["$]/m],
    ['APL', 4, /[⍵⍺⎕⍞⍴⍳⍎⍕⌿⍀]/],
    ['Uiua', 3, /(^|\s)&(sc|ru|pf)\b/],
    ['Uiua', 9, /[⍜⊜⊃⊙⋕⍥⍢⧻⇌]/],

    ['Python 3', 3, /^[ \t]*(def\s+\w+\s*\(.*\)\s*(->.*)?:|class\s+\w+\s*(\(.*\))?:|(if|elif|while)\b.*[^:]:\s*([^:=].*)?$|(else|try)\s*:(?!:)|(for\s+.+\s+in|with)\s.*[^:]:(?!:)\s*(\S.*)?$)/m],
    ['Python 3', 3, /^\s*from\s+[\w.]+\s+import\s|\bsys\.std(in|out)\b|\bint\(\s*input\(|\bmap\(\s*(int|float|str)\s*,/m],
    ['Python 3', 2, /(^|[^.\w])input\(|^\s*import\s+[a-z_][\w.]*(\s+as\s+\w+)?(\s*,\s*\w+)*\s*$/m],
    ['Python 3', 1, /(^|[^.\w$])print\(/m],
    ['Python 3', 2, /^print\(.*\)\s*(#.*)?$/m],
    ['Python 3', 1, /\bfor\s+\w+(\s*,\s*\w+)*\s+in\b|\blambda\b.*:|\bnot\s+in\b/],
];
const SHEBANGS = {python: 'Python 3', bash: 'Bash', sh: 'Bash', node: 'JavaScript (Node.js)', perl: 'Perl', ruby: 'Ruby', php: 'PHP', julia: 'Julia'};
const ENOUGH = 3;
const MAX_READ = 20000;   // characters

// The language, or null when it isn't clear.
function detectLanguage(code) {
    const text = code.slice(0, MAX_READ);
    const shebang = text.match(/^#!.*?\b(python|bash|sh|node|perl|ruby|php|julia)[\d.]*\s*$/m);
    if (shebang && text.startsWith('#!')) return SHEBANGS[shebang[1]];
    const scores = {};
    for (const [language, weight, pattern] of SIGNS) {
        if (pattern.test(text)) scores[language] = (scores[language] ?? 0) + weight;
    }
    const [first, second] = Object.entries(scores).sort((a, b) => b[1] - a[1]);
    return first && first[1] >= ENOUGH && first[1] > (second?.[1] ?? 0) ? first[0] : null;
}
