import { Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { VideoCard } from "@/components/VideoCard";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, PageHeader, Skeleton } from "@/components/ui/misc";
import { useVideos } from "@/hooks/useApi";

export default function Studio() {
  const { data, isLoading, error, refetch } = useVideos({ sort: "created_desc", page_size: 60 });
  return (
    <>
      <PageHeader title="AI metadata studio" subtitle="Pick a video to generate and edit its title, description, tags and thumbnail. Generation runs on your local model (or an editable rule-based draft)." />
      {error ? <ErrorState error={error} retry={refetch} /> : isLoading ? <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-64 rounded-2xl" />)}</div>
        : data!.items.length === 0 ? <EmptyState icon={Sparkles} title="No videos to work on" body="Import a video first." action={<Link to="/import"><Button variant="primary">Import videos</Button></Link>} />
        : <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">{data!.items.map((v) => <VideoCard key={v.id} video={v} to={`/studio/${v.id}`} />)}</div>}
    </>
  );
}
