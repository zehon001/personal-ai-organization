import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Render human and runtime messages without executing HTML or fetching embedded media. */
export default function RichText({ text }: { text: string }) {
  return (
    <div className="rich-text">
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{
          img: ({ alt }) => <span>{alt || "图片附件"}</span>,
          a: ({ href, children }) =>
            href?.startsWith("https://") || href?.startsWith("http://") ? (
              <a href={href} target="_blank" rel="noopener noreferrer">
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}
